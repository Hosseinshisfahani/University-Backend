from django.apps import apps
from django.core.checks import Error, Tags, register

DROPPED_MODEL_NAMES = (
    "SessionType",
    "TherapistSessionOffer",
    "TherapistAvailability",
    "AvailabilityException",
    "LeaveRequest",
    "AppointmentSlot",
    "Appointment",
    "TherapistReview",
    "PsychometricForm",
    "PsychometricResponse",
    "Workshop",
    "WorkshopEnrollment",
    "WorkshopSession",
    "WorkshopResource",
    "WorkshopSessionProgress",
    "WorkshopCertificate",
    "BlogPost",
    "NewsSlide",
    "SitePage",
    "ProductCategory",
    "Product",
    "Coupon",
    "Cart",
    "CartItem",
    "Order",
    "OrderItem",
    "CouponRedemption",
)


@register(Tags.models)
def extracted_models_are_not_in_the_institute_app(app_configs, **kwargs):
    """Scheduling, shop, content, forms, and reviews no longer have psy tables."""

    if app_configs is not None and not any(config.label == "psy_institute" for config in app_configs):
        return []
    present = {model.__name__ for model in apps.get_app_config("psy_institute").get_models()}
    return [
        Error(
            f"psy_institute.{name} is still installed. It belongs to a shared module.",
            hint="Remove the model and drop its table with a DeleteModel migration.",
            id="psy_institute.E001",
        )
        for name in DROPPED_MODEL_NAMES
        if name in present
    ]
