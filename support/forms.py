from django import forms

from .models import HelpRequest


class ReplyForm(forms.Form):
    text = forms.CharField(label="Message", max_length=2000, widget=forms.Textarea(attrs={"rows": 5}))


class AskForm(ReplyForm):
    reason = forms.ChoiceField(label="What's wrong?", choices=HelpRequest.Reason)
    field_order = ["reason", "text"]
