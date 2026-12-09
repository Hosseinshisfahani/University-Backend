"""Psychology institute domain models.

Clinic people, clinical records, and support tickets stay here.
Scheduling, workshops, the shop, psychometrics, reviews, and CMS live in
the shared modules.

Finance is integrated with opaque reference strings like:
(``payment_ref``,``deposit_ledger_ref``, ``refund_ledger_ref``, ``withdrawal_ref``).

This app never mutates ``Wallet.balance`` — all money movement goes through 
``apps.kernel.finance.services``.

"""

from __future__ import annotations

from django.conf import settings
from django.contrib.contenttypes.fields import GenericRelation
from django.db import models

from apps.kernel.core.models import TimeStampedModel


def default_psy_institute_id():
    """Rows created before a caller passes an institute stay on the psy center."""
    from apps.kernel.tenancy.models import Institute

    return Institute.objects.only("id").get(slug="psy").pk


class PsyScopedModel(TimeStampedModel):
    """Retained psy clinical and ticket rows. Shared modules do not use this."""

    institute = models.ForeignKey(
        "tenancy.Institute",
        on_delete=models.PROTECT,
        related_name="+",
        default=default_psy_institute_id,
        verbose_name="مرکز",
    )

    class Meta:
        abstract = True


# ===========================================================================
# People
# ===========================================================================


class TherapistProfile(PsyScopedModel):
    """Clinic therapist. One-to-one with the auth user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="therapist_profile",
        verbose_name="کاربر",
    )
    display_name = models.CharField(max_length=120, verbose_name="نام نمایشی")
    profile_image = models.ImageField(
        upload_to="psy/therapists/",
        blank=True,
        max_length=500,
        verbose_name="تصویر پروفایل",
    )
    bio = models.TextField(blank=True, verbose_name="معرفی")
    specialties = models.JSONField(default=list, blank=True, verbose_name="تخصص‌ها")
    is_accepting_patients = models.BooleanField(
        default=True, verbose_name="پذیرش مراجع"
    )
    is_active = models.BooleanField(default=True, verbose_name="فعال")
    provider = models.OneToOneField(
        "booking.Provider",
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="therapist_profile",
        verbose_name="ارائه‌دهنده نوبت",
    )
    shared_reviews = GenericRelation(
        "reviews.Review",
        content_type_field="target_type",
        object_id_field="target_id",
        related_query_name="shared_review",
    )

    class Meta:
        ordering = ["display_name"]
        verbose_name = "درمانگر"
        verbose_name_plural = "درمانگران"

    def __str__(self) -> str:
        return self.display_name


class PatientProfile(PsyScopedModel):
    """Clinic patient. One-to-one with the auth user."""

    user = models.OneToOneField(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="patient_profile",
        verbose_name="کاربر",
    )
    national_id = models.CharField(
        max_length=20, blank=True, db_index=True, verbose_name="کد ملی"
    )
    phone = models.CharField(max_length=32, blank=True, verbose_name="تلفن")
    birth_date = models.DateField(null=True, blank=True, verbose_name="تاریخ تولد")
    notes_internal = models.TextField(blank=True, verbose_name="یادداشت داخلی")

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "مراجع"
        verbose_name_plural = "مراجعان"

    def __str__(self) -> str:
        return f"Patient<{self.user_id}>"



class PsyReviewContext(PsyScopedModel):
    """Psychology eligibility stays here until booking owns the appointment.

    One completed appointment owned by the patient can have one review.
    The shared review targets the therapist profile for now.
    """

    review = models.OneToOneField(
        "reviews.Review",
        on_delete=models.CASCADE,
        related_name="psy_context",
        verbose_name="نظر",
    )
    appointment = models.OneToOneField(
        "booking.Appointment",
        on_delete=models.CASCADE,
        related_name="review_context",
        verbose_name="نوبت",
    )
    patient = models.ForeignKey(
        PatientProfile,
        on_delete=models.PROTECT,
        related_name="review_contexts",
        verbose_name="مراجع",
    )

    class Meta:
        verbose_name = "زمینه نظر روان‌شناسی"
        verbose_name_plural = "زمینه‌های نظر روان‌شناسی"


class SessionNote(PsyScopedModel):
    """Therapist note on an appointment. Hidden from the patient unless shared."""

    appointment = models.ForeignKey(
        "booking.Appointment",
        on_delete=models.CASCADE,
        related_name="notes",
        verbose_name="نوبت",
    )
    author = models.ForeignKey(
        TherapistProfile,
        on_delete=models.PROTECT,
        related_name="session_notes",
        verbose_name="نویسنده",
    )
    body = models.TextField(verbose_name="متن")
    shared_with_patient = models.BooleanField(
        default=False, verbose_name="نمایش به مراجع"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "یادداشت جلسه"
        verbose_name_plural = "یادداشت های جلسه"


# ===========================================================================
# Clinical records (private EHR — never visible to patients)
# ===========================================================================


class ClinicalReport(PsyScopedModel):
    """Mandatory private report after a completed appointment.

    Distinct from ``SessionNote``. Patients never see this record.
    """

    appointment = models.OneToOneField(
        "booking.Appointment",
        on_delete=models.PROTECT,
        related_name="clinical_report",
        verbose_name="نوبت",
    )
    therapist = models.ForeignKey(
        TherapistProfile,
        on_delete=models.PROTECT,
        related_name="clinical_reports",
        verbose_name="درمانگر",
    )
    patient = models.ForeignKey(
        PatientProfile,
        on_delete=models.PROTECT,
        related_name="clinical_reports",
        verbose_name="مراجع",
    )
    summary = models.TextField(verbose_name="خلاصه جلسه")
    assessment = models.TextField(verbose_name="ارزیابی بالینی")
    treatment_plan = models.TextField(verbose_name="طرح درمان")
    risk_flags = models.JSONField(
        default=list, blank=True, verbose_name="پرچم‌های خطر"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "گزارش بالینی"
        verbose_name_plural = "گزارش‌های بالینی"
        indexes = [
            models.Index(fields=["patient", "-created_at"]),
            models.Index(fields=["therapist", "-created_at"]),
        ]

    def __str__(self) -> str:
        return f"ClinicalReport<{self.pk}> appt={self.appointment_id}"


class FileAccessRequest(PsyScopedModel):
    """Therapist request for temporary access to a patient's master file."""

    class Status(models.TextChoices):
        PENDING = "pending", "Pending"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        EXPIRED = "expired", "Expired"

    therapist = models.ForeignKey(
        TherapistProfile,
        on_delete=models.CASCADE,
        related_name="file_access_requests",
        verbose_name="درمانگر",
    )
    patient = models.ForeignKey(
        PatientProfile,
        on_delete=models.CASCADE,
        related_name="file_access_requests",
        verbose_name="مراجع",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PENDING,
        db_index=True,
        verbose_name="وضعیت",
    )
    reason = models.TextField(blank=True, verbose_name="دلیل")
    decision_note = models.TextField(blank=True, verbose_name="یادداشت تصمیم")
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="granted_file_access_requests",
        verbose_name="تأییدکننده",
    )
    decided_at = models.DateTimeField(
        null=True, blank=True, verbose_name="تاریخ تصمیم"
    )
    expires_at = models.DateTimeField(
        null=True, blank=True, verbose_name="انقضا"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "درخواست دسترسی پرونده"
        verbose_name_plural = "درخواست‌های دسترسی پرونده"
        indexes = [
            models.Index(fields=["patient", "status"]),
            models.Index(fields=["therapist", "status"]),
        ]

    def __str__(self) -> str:
        return (
            f"FileAccess<{self.pk}> t={self.therapist_id} "
            f"p={self.patient_id} ({self.status})"
        )


# ===========================================================================
# Support tickets
# ===========================================================================


class Ticket(PsyScopedModel):
    """Patient support thread. Withdrawal tickets store a finance ref, not a wallet write."""

    class Type(models.TextChoices):
        GENERAL = "general", "General"
        WITHDRAWAL = "withdrawal", "Withdrawal"
        COMPLAINT = "complaint", "Complaint"

    class Status(models.TextChoices):
        OPEN = "open", "Open"
        IN_PROGRESS = "in_progress", "In progress"
        RESOLVED = "resolved", "Resolved"
        CLOSED = "closed", "Closed"

    patient = models.ForeignKey(
        PatientProfile,
        on_delete=models.CASCADE,
        related_name="tickets",
        verbose_name="مراجع",
    )
    type = models.CharField(
        max_length=16,
        choices=Type.choices,
        default=Type.GENERAL,
        verbose_name="نوع",
    )
    subject = models.CharField(max_length=200, verbose_name="موضوع")
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.OPEN,
        db_index=True,
        verbose_name="وضعیت",
    )
    withdrawal_ref = models.CharField(
        max_length=64, blank=True, verbose_name="مرجع برداشت"
    )
    bank_details_snapshot = models.JSONField(
        default=dict, blank=True, verbose_name="اطلاعات بانکی"
    )

    class Meta:
        ordering = ["-created_at"]
        verbose_name = "تیکت"
        verbose_name_plural = "تیکت ها"


class TicketMessage(PsyScopedModel):
    """One message on a ticket. ``is_staff_reply`` marks clinic-admin replies."""

    ticket = models.ForeignKey(
        Ticket,
        on_delete=models.CASCADE,
        related_name="messages",
        verbose_name="تیکت",
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="psy_ticket_messages",
        verbose_name="نویسنده",
    )
    body = models.TextField(verbose_name="متن")
    is_staff_reply = models.BooleanField(
        default=False, verbose_name="پاسخ کارکنان"
    )

    class Meta:
        ordering = ["created_at"]
        verbose_name = "پیام تیکت"
        verbose_name_plural = "پیام های تیکت"

