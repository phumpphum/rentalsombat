from django.db import models
from django.utils import timezone
from decimal import Decimal

class Room(models.Model):
    BUILDING_CHOICES = [
        ('A', 'แถว A'),
        ('B', 'แถว B'),
        ('C', 'แถว C'),
        ('D', 'แถว D'),
        ('E', 'แถว E'),
        ('F', 'แถว F'),
    ]

    number = models.CharField(max_length=10, unique=True, verbose_name="เลขห้อง")
    building = models.CharField(
        max_length=1,
        choices=BUILDING_CHOICES,
        verbose_name="แถว"
    )

    price = models.DecimalField(max_digits=7, decimal_places=2, default=2000)
    elec_rate = models.DecimalField(max_digits=5, decimal_places=2, default=9)
    water_rate = models.DecimalField(max_digits=5, decimal_places=2, default=10)

    class Meta:
        ordering = ['building', 'number']

    def __str__(self):
        return f"แถว {self.building} - {self.number}"

class Tenant(models.Model):
    name = models.CharField(max_length=100, verbose_name="ชื่อผู้เช่า")
    room = models.ForeignKey(Room, on_delete=models.SET_NULL, null=True, verbose_name="ห้องพัก")
    phone = models.CharField(max_length=15, blank=True, verbose_name="เบอร์โทร")
    move_in_date = models.DateField(default=timezone.now, verbose_name="วันที่เข้าอยู่")

    def __str__(self):
        return f"{self.name} ({self.room})"

class Invoice(models.Model):
    MONTH_CHOICES = [
        (1, 'มกราคม'), (2, 'กุมภาพันธ์'), (3, 'มีนาคม'), (4, 'เมษายน'),
        (5, 'พฤษภาคม'), (6, 'มิถุนายน'), (7, 'กรกฎาคม'), (8, 'สิงหาคม'),
        (9, 'กันยายน'), (10, 'ตุลาคม'), (11, 'พฤศจิกายน'), (12, 'ธันวาคม'),
    ]

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, verbose_name="ผู้เช่า")
    month = models.IntegerField(choices=MONTH_CHOICES, verbose_name="ประจำเดือน")
    year = models.IntegerField(default=timezone.now().year, verbose_name="ปี")
    
    # มิเตอร์ไฟ
    prev_elec = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="มิเตอร์ไฟ (ก่อน)")
    curr_elec = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="มิเตอร์ไฟ (หลัง)")
    
    # มิเตอร์น้ำ
    prev_water = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="มิเตอร์น้ำ (ก่อน)")
    curr_water = models.DecimalField(max_digits=10, decimal_places=2, default=0, verbose_name="มิเตอร์น้ำ (หลัง)")

    is_paid = models.BooleanField(default=False, verbose_name="สถานะจ่ายเงิน")
    
    # ฟิลด์คำนวณ (ไม่ต้องกรอก ระบบจะคำนวณเอง)
    total_rent = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="รวมค่าเช่า")
    total_elec = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="รวมค่าไฟ")
    total_water = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="รวมค่าน้ำ")
    grand_total = models.DecimalField(max_digits=10, decimal_places=2, blank=True, null=True, verbose_name="ยอดสุทธิ")

    class Meta:
        ordering = ['-year', '-month', 'tenant__room__number']
        unique_together = ('tenant', 'month', 'year') # ห้ามสร้างบิลซ้ำเดือนเดิม

    def save(self, *args, **kwargs):
        room = self.tenant.room

        # กัน None เฉพาะตอนคำนวณ
        prev_elec = self.prev_elec or 0
        curr_elec = self.curr_elec or 0
        prev_water = self.prev_water or 0
        curr_water = self.curr_water or 0

        elec_units = curr_elec - prev_elec
        water_units = curr_water - prev_water

        # คำนวณยอดเงิน (แปลงเป็น Decimal ถ้าจำเป็น แต่ปกติดึงจาก DB จะเป็น Decimal อยู่แล้ว)
        self.total_rent = room.price
        self.total_elec = elec_units * room.elec_rate
        self.total_water = water_units * room.water_rate
        
        # รวมยอดสุทธิ
        self.grand_total = self.total_rent + self.total_elec + self.total_water

        super().save(*args, **kwargs)

    def __str__(self):
        return f"บิล {self.get_month_display()} - {self.tenant.name}"

    @property
    def total_price(self):
        return self.grand_total or 0