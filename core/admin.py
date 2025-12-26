from django.contrib import admin
from .models import Room, Tenant, Invoice

@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):
    list_display = ('number', 'building', 'price', 'elec_rate', 'water_rate')
    list_filter = ('building',)

@admin.register(Tenant)
class TenantAdmin(admin.ModelAdmin):
    list_display = ('name', 'room', 'phone', 'move_in_date')

@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    # แสดงคอลัมน์ที่จำเป็น
    list_display = ['tenant_name', 'room_number', 'month_year', 'curr_elec', 'curr_water', 'grand_total']
    
    # ตัวกรองขวามือ (สำคัญมากสำหรับการ Debug)
    list_filter = ['year', 'month', 'tenant__room__building', 'is_paid']
    
    # ช่องค้นหา
    search_fields = ['tenant__name', 'tenant__room__number']
    
    # แก้ไขตัวเลขได้ทันทีจากหน้า Admin
    list_editable = ['curr_elec', 'curr_water']

    def tenant_name(self, obj):
        return obj.tenant.name
    tenant_name.short_description = 'ผู้เช่า'

    def room_number(self, obj):
        if obj.tenant and obj.tenant.room:
            return obj.tenant.room.number
        return "-"
    room_number.short_description = 'ห้อง'

    def month_year(self, obj):
        return f"{obj.get_month_display()} {obj.year}"
    month_year.short_description = 'ประจำเดือน'