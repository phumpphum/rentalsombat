from django.urls import path
from . import views

urlpatterns = [
    path("", views.home, name="home"),

    # owner A/B/C
    path("meter/", views.meter_input_view, name="meter_input"),
    path("meter/<int:year>/<int:month>/", views.meter_input_view, name="meter_input_date"),

    # owner D/E/F (DEF)
   # DEF (หน้า default ใช้เดือนปัจจุบัน)
    path("def/", views.meter_input_group_def, name="meter_input_group_def"),

    # DEF (ระบุปี/เดือน)
    path("def/<int:year>/<int:month>/", views.meter_input_group_def, name="meter_input_group_def_date"),

    path(
        "print-receipt/<int:invoice_id>/",
        views.print_receipt_view,
        name="print_receipt"
    ),
]
