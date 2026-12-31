import re
from decimal import Decimal

from django import forms
from django.conf import settings
from django.core.files.uploadedfile import UploadedFile
from django.db import transaction
from django.utils.text import slugify

from billing.gst import valid_gstin
from catalog.images import prepare_photo
from catalog.models import Category, Product
from web.models import FIELDS, StoreDetails
from web.templatetags.money import percent


PACKED = ["packed_weight", "packed_length", "packed_width", "packed_height"]


class ProductForm(forms.ModelForm):
    # The stock shown when the page opened. See save().
    stock_was = forms.IntegerField(widget=forms.HiddenInput, required=False)

    gst_rate = forms.TypedChoiceField(label="GST rate", required=False, coerce=Decimal, empty_value=None)

    class Meta:
        model = Product
        fields = ["name", "category", "description", "price", "gst_rate", "hsn_code", "stock", "image", *PACKED, "is_active"]
        labels = {"price": "Price (₹, including taxes)", "hsn_code": "HSN code (4, 6 or 8 digits)", "stock": "In stock", "image": "Photo (up to 5 MB)",
                  "packed_weight": "Weight (grams)", "packed_length": "Length (cm)", "packed_width": "Width (cm)", "packed_height": "Height (cm)",
                  "is_active": "Show in the shop"}
        help_texts = {"is_active": ""}
        widgets = {"description": forms.Textarea(attrs={"rows": 5}), "image": forms.FileInput(attrs={"accept": "image/*"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.initial["stock_was"] = self.instance.stock
        rates = {Decimal(rate) for rate in settings.GST_RATES}
        if self.instance.gst_rate is not None:
            rates.add(self.instance.gst_rate)  # keeps an old rate selectable
        self.fields["gst_rate"].choices = [("", "Not set"), *((format(rate.normalize(), "f"), percent(rate)) for rate in sorted(rates))]
        if self.instance.gst_rate is not None:
            self.initial["gst_rate"] = format(self.instance.gst_rate.normalize(), "f")

    def clean_image(self):
        image = self.cleaned_data["image"]
        if not isinstance(image, UploadedFile):
            return image  # no new photo was chosen
        if image.size > 5 * 1024 * 1024:
            raise forms.ValidationError("Photos can be up to 5 MB.")
        return prepare_photo(image)

    @transaction.atomic
    def save(self, commit=True):
        """
        Changes the stock by the difference you typed. If you change 10 to 15 while a customer
        buys 2, the result is 13, not 15, so the sale isn't lost.
        """
        if self.instance.pk:
            now = Product.objects.select_for_update().get(pk=self.instance.pk).stock
            before = self.cleaned_data["stock_was"]
            if before is not None:
                self.instance.stock = max(0, now + self.cleaned_data["stock"] - before)
        return super().save(commit)


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name"]

    def clean_name(self):
        name = self.cleaned_data["name"]
        slug = slugify(name)
        if not slug:
            raise forms.ValidationError("Use at least one English letter or number.")
        if not self.instance.pk:
            if Category.objects.filter(slug=slug).exists():
                raise forms.ValidationError("There is already a category like this.")
            self.instance.slug = slug  # stays the same after renaming, so old links keep working
        return name


class ParcelForm(forms.Form):
    """The packed box. The names match the Shipment model."""

    weight = forms.IntegerField(label="Weight (grams)", min_value=1, max_value=100_000)
    length = forms.IntegerField(label="Length (cm)", min_value=1, max_value=300)
    width = forms.IntegerField(label="Width (cm)", min_value=1, max_value=300)
    height = forms.IntegerField(label="Height (cm)", min_value=1, max_value=300)


class ShipForm(forms.Form):
    courier = forms.CharField(max_length=60)
    tracking_number = forms.CharField(max_length=80, required=False, label="Tracking number (AWB)")


class StoreForm(forms.ModelForm):
    class Meta:
        model = StoreDetails
        fields = FIELDS
        labels = {"legal_name": "Business name", "address": "Return address, with PIN code", "phone": "Phone", "email": "Email for customers (optional)",
                  "gstin": "GST number (leave empty if you aren’t registered)", "grievance_officer": "Grievance officer, who answers complaints (optional)"}
        widgets = {"address": forms.Textarea(attrs={"rows": 4}), "phone": forms.TextInput(attrs={"type": "tel"})}

    def clean_address(self):
        address = self.cleaned_data["address"]
        if not re.search(r"(?<!\d)[1-9]\d{2} ?\d{3}(?!\d)", address):
            raise forms.ValidationError("Add the 6-digit PIN code, so parcels can come back.")
        return address

    def clean_phone(self):
        phone = self.cleaned_data["phone"]
        if not re.fullmatch(r"\+?[\d -]+", phone) or not 10 <= len(re.sub(r"\D", "", phone)) <= 12:
            raise forms.ValidationError("Enter a phone number with 10 digits.")
        return phone

    def clean_gstin(self):
        gstin = self.cleaned_data["gstin"].upper()
        if gstin and not valid_gstin(gstin):
            raise forms.ValidationError("This isn’t a valid GST number. Check each letter and digit.")
        return gstin
