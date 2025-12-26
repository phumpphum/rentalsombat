from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import F, Sum, ExpressionWrapper, DecimalField, Value
from django.db.models.functions import Coalesce, Cast
from django.http import JsonResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone

from .models import Room, Invoice


# ---------------------------
# Landing Page (Public)
# ---------------------------
def home(request):
    return render(request, "core/home.html")


# ---------------------------
# Helpers
# ---------------------------
def _clean_decimal(v):
    """รับ string/number แล้วคืน Decimal หรือ None"""
    try:
        if v is None or str(v).strip() == "":
            return None
        return Decimal(str(v).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def _prev_month_year(year: int, month: int):
    """คืนค่า (prev_mo, prev_yr) จากปี/เดือนปัจจุบัน"""
    prev_date = timezone.datetime(year, month, 1) - timezone.timedelta(days=1)
    return prev_date.month, prev_date.year


def _calc_totals_from_meter(invoices_qs):
    """
    คืนค่า (total_elec_amount, total_water_amount)
    โดยคำนวณจาก (curr-prev) * rate
    ป้องกัน FieldError mixed types ด้วย Cast ทั้งหมดเป็น Decimal
    """
    DEC = DecimalField(max_digits=12, decimal_places=2)
    ZERO = Value(0, output_field=DEC)

    curr_elec = Cast(F("curr_elec"), output_field=DEC)
    prev_elec = Cast(F("prev_elec"), output_field=DEC)
    curr_water = Cast(F("curr_water"), output_field=DEC)
    prev_water = Cast(F("prev_water"), output_field=DEC)

    elec_rate = Cast(F("tenant__room__elec_rate"), output_field=DEC)
    water_rate = Cast(F("tenant__room__water_rate"), output_field=DEC)

    diff_elec = ExpressionWrapper(curr_elec - prev_elec, output_field=DEC)
    diff_water = ExpressionWrapper(curr_water - prev_water, output_field=DEC)

    elec_amount_expr = ExpressionWrapper(diff_elec * elec_rate, output_field=DEC)
    water_amount_expr = ExpressionWrapper(diff_water * water_rate, output_field=DEC)

    agg = invoices_qs.aggregate(
        total_elec_amount=Coalesce(Sum(elec_amount_expr, output_field=DEC), ZERO),
        total_water_amount=Coalesce(Sum(water_amount_expr, output_field=DEC), ZERO),
    )
    return agg["total_elec_amount"], agg["total_water_amount"]


THAI_MONTHS = [
    (1, "มกราคม"),
    (2, "กุมภาพันธ์"),
    (3, "มีนาคม"),
    (4, "เมษายน"),
    (5, "พฤษภาคม"),
    (6, "มิถุนายน"),
    (7, "กรกฎาคม"),
    (8, "สิงหาคม"),
    (9, "กันยายน"),
    (10, "ตุลาคม"),
    (11, "พฤศจิกายน"),
    (12, "ธันวาคม"),
]


# =========================================================
# OWNER 1 : กลุ่ม ABC (A, B, C)
# =========================================================
@login_required
def meter_input_view(request, year=None, month=None):
    now = timezone.now()
    year = int(year) if year else now.year
    month = int(month) if month else now.month

    rooms = Room.objects.filter(building__in=["A", "B", "C"]).order_by("building", "number")
    prev_mo, prev_yr = _prev_month_year(year, month)

    # ---------------- POST ----------------
    if request.method == "POST":
        saved_count = 0

        for room in rooms:
            tenant = room.tenant_set.first()
            if not tenant:
                continue

            v_elec = _clean_decimal(request.POST.get(f"elec_{room.id}"))
            v_water = _clean_decimal(request.POST.get(f"water_{room.id}"))
            v_prev_elec = _clean_decimal(request.POST.get(f"prev_elec_{room.id}"))
            v_prev_water = _clean_decimal(request.POST.get(f"prev_water_{room.id}"))

            # ถ้ายังไม่กรอกอะไร และยังไม่มีบิลเดือนนี้ → ข้าม
            if v_elec is None and v_water is None and not Invoice.objects.filter(
                tenant=tenant, month=month, year=year
            ).exists():
                continue

            invoice, _ = Invoice.objects.get_or_create(
                tenant=tenant,
                month=month,
                year=year,
                defaults={"prev_elec": 0, "prev_water": 0},
            )

            # เดือน 1 กรอก prev เองได้
            if month == 1:
                if v_prev_elec is not None:
                    invoice.prev_elec = v_prev_elec
                if v_prev_water is not None:
                    invoice.prev_water = v_prev_water
            else:
                # เดือนอื่นดึง prev จากเดือนก่อน
                last_inv = Invoice.objects.filter(tenant=tenant, month=prev_mo, year=prev_yr).first()
                if last_inv:
                    invoice.prev_elec = last_inv.curr_elec
                    invoice.prev_water = last_inv.curr_water
                else:
                    invoice.prev_elec = invoice.prev_elec or 0
                    invoice.prev_water = invoice.prev_water or 0

            if v_elec is not None:
                invoice.curr_elec = v_elec
            if v_water is not None:
                invoice.curr_water = v_water

            invoice.save()
            saved_count += 1

        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"status": "success", "message": f"บันทึก {saved_count} ห้อง"})

        messages.success(request, f"บันทึกสำเร็จ {saved_count} ห้อง")
        return redirect("meter_input_date", year=year, month=month)

    # ---------------- GET ----------------
    invoices = Invoice.objects.filter(
        month=month, year=year, tenant__room__in=rooms
    ).select_related("tenant__room")

    prev_invoices = Invoice.objects.filter(
        month=prev_mo, year=prev_yr, tenant__room__in=rooms
    ).select_related("tenant__room")

    total_elec, total_water = _calc_totals_from_meter(invoices)
    total_rent = sum((i.total_rent or 0) for i in invoices)
    total_revenue = (total_rent or 0) + (total_elec or 0) + (total_water or 0)

    context = {
        "rooms": rooms,
        "current_year": year,
        "current_month": month,
        "thai_months": THAI_MONTHS,
        "invoices_map": {i.tenant.room.id: i for i in invoices},
        "prev_invoices_map": {i.tenant.room.id: i for i in prev_invoices},
        "invoices_count": invoices.count(),
        "total_rent": total_rent,
        "total_elec": total_elec,
        "total_water": total_water,
        "total_revenue": total_revenue,
    }
    return render(request, "core/meter_input.html", context)


# =========================================================
# OWNER 2 : กลุ่ม DEF (D, E, F)
#   - เดือน 1: กรอก prev ได้
#   - เดือน 2-12: ล็อค prev และดึง prev จากเดือนก่อนหน้าอัตโนมัติ
# =========================================================
@login_required
def meter_input_group_def(request, year=None, month=None):
    now = timezone.now()
    current_year = int(year) if year else now.year
    current_month = int(month) if month else now.month

    rooms = Room.objects.filter(building__in=["D", "E", "F"]).order_by("building", "number")
    prev_mo, prev_yr = _prev_month_year(current_year, current_month)

    # ---------------- POST ----------------
    if request.method == "POST":
        saved_count = 0

        for room in rooms:
            tenant = room.tenant_set.first()
            if not tenant:
                continue

            v_elec = _clean_decimal(request.POST.get(f"elec_{room.id}"))
            v_water = _clean_decimal(request.POST.get(f"water_{room.id}"))
            v_prev_elec = _clean_decimal(request.POST.get(f"prev_elec_{room.id}"))
            v_prev_water = _clean_decimal(request.POST.get(f"prev_water_{room.id}"))

            # ถ้ายังไม่กรอกอะไร และยังไม่มีบิลเดือนนี้ → ข้าม
            if v_elec is None and v_water is None and not Invoice.objects.filter(
                tenant=tenant, month=current_month, year=current_year
            ).exists():
                continue

            invoice, _ = Invoice.objects.get_or_create(
                tenant=tenant,
                month=current_month,
                year=current_year,
                defaults={"prev_elec": 0, "prev_water": 0},
            )

            if current_month == 1:
                # เดือน 1 กรอก prev ได้
                if v_prev_elec is not None:
                    invoice.prev_elec = v_prev_elec
                if v_prev_water is not None:
                    invoice.prev_water = v_prev_water
            else:
                # เดือน 2-12 ดึง prev จากเดือนก่อนหน้าเสมอ
                last_inv = Invoice.objects.filter(
                    tenant=tenant, month=prev_mo, year=prev_yr
                ).order_by("-id").first()

                if last_inv:
                    invoice.prev_elec = last_inv.curr_elec
                    invoice.prev_water = last_inv.curr_water
                else:
                    # ถ้าไม่มีบิลเดือนก่อนจริง ๆ (เช่นเพิ่งสร้าง tenant) ให้กันพังไว้
                    invoice.prev_elec = invoice.prev_elec or 0
                    invoice.prev_water = invoice.prev_water or 0

            if v_elec is not None:
                invoice.curr_elec = v_elec
            if v_water is not None:
                invoice.curr_water = v_water

            invoice.save()
            saved_count += 1

        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"status": "success", "message": f"บันทึก {saved_count} ห้อง"})

        messages.success(request, f"บันทึกสำเร็จ {saved_count} ห้อง")
        return redirect("meter_input_group_def", year=current_year, month=current_month)

    # ---------------- GET ----------------
    invoices = Invoice.objects.filter(
        month=current_month, year=current_year, tenant__room__in=rooms
    ).select_related("tenant__room")

    prev_invoices = Invoice.objects.filter(
        month=prev_mo, year=prev_yr, tenant__room__in=rooms
    ).select_related("tenant__room")

    total_elec, total_water = _calc_totals_from_meter(invoices)
    total_rent = sum((i.total_rent or 0) for i in invoices)
    total_revenue = (total_rent or 0) + (total_elec or 0) + (total_water or 0)

    context = {
        "rooms": rooms,
        "current_year": current_year,
        "current_month": current_month,
        "thai_months": THAI_MONTHS,
        "invoices_map": {i.tenant.room.id: i for i in invoices},
        "prev_invoices_map": {i.tenant.room.id: i for i in prev_invoices},
        "invoices_count": invoices.count(),
        "total_rent": total_rent,
        "total_elec": total_elec,
        "total_water": total_water,
        "total_revenue": total_revenue,
    }
    return render(request, "core/meter_input_group_def.html", context)


# =========================================================
# Print Receipt
# =========================================================
@login_required
def print_receipt_view(request, invoice_id):
    invoice = get_object_or_404(Invoice, id=invoice_id)

    prev_elec = invoice.prev_elec or 0
    curr_elec = invoice.curr_elec or 0
    prev_water = invoice.prev_water or 0
    curr_water = invoice.curr_water or 0

    context = {
        "invoice": invoice,
        "room": invoice.tenant.room if invoice.tenant and invoice.tenant.room else None,
        "tenant": invoice.tenant,
        "elec_unit": curr_elec - prev_elec,
        "water_unit": curr_water - prev_water,
    }
    return render(request, "core/receipt_print.html", context)