from django.urls import path

from . import couriers, invoices, store, views

urlpatterns = [
    path("", views.dashboard, name="panel"),
    path("orders/", views.orders, name="panel-orders"),
    path("orders/<str:number>/", views.order, name="panel-order"),
    path("orders/<str:number>/action/", views.order_action, name="panel-order-action"),
    path("orders/<str:number>/courier/", couriers.courier_action, name="panel-courier"),
    path("orders/<str:number>/refund/", views.refund, name="panel-refund"),
    path("print/labels/", views.print_page, {"kind": "labels"}, name="panel-labels"),
    path("print/courier-labels/", couriers.courier_labels, name="panel-courier-labels"),
    path("print/slips/", views.print_page, {"kind": "slips"}, name="panel-slips"),
    path("print/invoices/", invoices.print_invoices, name="panel-invoices"),
    path("print/document/<int:pk>/", invoices.print_document, name="panel-document"),
    path("make/invoices/", invoices.make_invoices, name="panel-make-invoices"),
    path("products/", views.products, name="panel-products"),
    path("products/new/", views.product_new, name="panel-product-new"),
    path("products/<int:pk>/", views.product_edit, name="panel-product"),
    path("products/<int:pk>/delete/", views.product_delete, name="panel-product-delete"),
    path("categories/", views.categories, name="panel-categories"),
    path("categories/<int:pk>/", views.categories, name="panel-category"),
    path("complaints/", views.complaints, name="panel-complaints"),
    path("complaints/<int:pk>/", views.complaint, name="panel-complaint"),
    path("store/", store.store_details, name="panel-store"),
    path("reports/", views.sales_report, name="panel-reports"),
    path("reports/gst/", invoices.gst_report, name="panel-gst"),
    path("reports/gst/download/", invoices.gst_download, name="panel-gst-download"),
    path("reports/download/", views.sales_download, name="panel-download"),
]
