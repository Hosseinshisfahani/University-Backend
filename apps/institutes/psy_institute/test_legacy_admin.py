"""The migrated schema keeps institute clinical tables and drops extracted ones."""

from django.apps import apps
from django.contrib.admin.sites import site
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.core.management import call_command
from django.db import connection
from django.test import RequestFactory, TestCase
from django.urls import reverse

from apps.institutes.psy_institute.checks import DROPPED_MODEL_NAMES
from apps.institutes.psy_institute.models import TherapistProfile
from apps.kernel.tenancy.models import Institute
from apps.kernel.tenancy.services import grant_roles
from apps.modules.booking.models import ServiceType
from apps.modules.content.models import NewsSlide, Post
from apps.modules.forms.models import Form
from apps.modules.lms.models import Course, Enrollment
from apps.modules.reviews.models import Review

User = get_user_model()

KEPT_PSY_TABLES = {
    "psy_institute_therapistprofile",
    "psy_institute_patientprofile",
    "psy_institute_psyreviewcontext",
    "psy_institute_sessionnote",
    "psy_institute_clinicalreport",
    "psy_institute_fileaccessrequest",
    "psy_institute_ticket",
    "psy_institute_ticketmessage",
}
KEPT_MODULE_TABLES = {
    "lms_course",
    "content_post",
    "content_newsslide",
    "booking_appointment",
    "booking_slot",
    "shop_product",
    "forms_form",
    "reviews_review",
}


def _perm(app_label, codename):
    return Permission.objects.get(content_type__app_label=app_label, codename=codename)


class SchemaInventoryTests(TestCase):
    def test_extracted_tables_are_gone_and_live_tables_remain(self):
        call_command("check")
        tables = set(connection.introspection.table_names())
        dropped = {f"psy_institute_{name.lower()}" for name in DROPPED_MODEL_NAMES}
        self.assertTrue(dropped.isdisjoint(tables))
        self.assertTrue(KEPT_PSY_TABLES <= tables)
        self.assertTrue(KEPT_MODULE_TABLES <= tables)
        installed = {model.__name__ for model in apps.get_app_config("psy_institute").get_models()}
        self.assertTrue(installed.isdisjoint(set(DROPPED_MODEL_NAMES)))
        self.assertFalse(
            Permission.objects.filter(
                content_type__app_label="psy_institute",
                codename="change_workshop",
            ).exists()
        )

    def test_clinic_profiles_stay_writable(self):
        user = User.objects.create_user(username="therapist", password="x")
        institute = Institute.objects.get(slug="psy")
        profile = TherapistProfile.objects.create(
            user=user,
            institute=institute,
            display_name="دکتر",
        )
        profile.display_name = "دکتر تازه"
        profile.save(update_fields=["display_name", "updated_at"])
        profile.refresh_from_db()
        self.assertEqual(profile.display_name, "دکتر تازه")


class ModuleAdminRegistryTests(TestCase):
    def test_module_models_are_registered(self):
        for model in (Course, Post, NewsSlide, ServiceType, Form, Review, Enrollment):
            self.assertTrue(site.is_registered(model))

        slide_admin = site._registry[NewsSlide]
        self.assertEqual(slide_admin.list_editable, ("sort_order", "is_published"))
        self.assertEqual(site._registry[Post].prepopulated_fields, {"slug": ("title",)})
        self.assertEqual(site._registry[Course].prepopulated_fields, {"slug": ("title",)})
        self.assertEqual(site._registry[ServiceType].prepopulated_fields, {"slug": ("name",)})
        self.assertIn("is_published", site._registry[NewsSlide].list_filter)

    def test_superuser_can_open_the_module_changelists(self):
        admin_user = User.objects.create_superuser(username="root", password="x", email="root@example.com")
        self.client.force_login(admin_user)
        for model in (Course, Post, NewsSlide, ServiceType, Form, Review):
            url = reverse(f"admin:{model._meta.app_label}_{model._meta.model_name}_changelist")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200, url)


class ModuleAdminWriteTests(TestCase):
    def setUp(self):
        self.psy = Institute.objects.get(slug="psy")
        self.family = Institute.objects.create(
            slug="family",
            name="خانواده",
            is_active=True,
            enabled_modules=["lms", "content", "booking", "forms"],
        )
        self.root = User.objects.create_superuser(username="root2", password="x", email="root2@example.com")
        self.client.force_login(self.root)

    def test_course_post_and_slide_admin_write_the_module_tables(self):
        course = self.client.post(
            reverse("admin:lms_course_add"),
            {
                "institute": self.psy.pk,
                "title": "دوره ادمین",
                "slug": "admin-course",
                "description": "",
                "body_md": "",
                "instructor": "",
                "capacity": "12",
                "price": "0",
                "starts_at_0": "",
                "starts_at_1": "",
                "ends_at_0": "",
                "ends_at_1": "",
                "recording_url": "",
                "is_published": "on",
            },
        )
        self.assertEqual(course.status_code, 302, course.content[:500])
        saved = Course.objects.get(slug="admin-course")
        self.assertEqual(saved.institute_id, self.psy.pk)
        self.assertTrue(saved.is_published)

        post = self.client.post(
            reverse("admin:content_post_add"),
            {
                "institute": self.psy.pk,
                "title": "مقاله ادمین",
                "slug": "admin-post",
                "excerpt": "",
                "body": "متن",
                "author": "",
                "published_at_0": "",
                "published_at_1": "",
                "is_published": "on",
            },
        )
        self.assertEqual(post.status_code, 302, post.content[:500])
        self.assertEqual(Post.objects.get(slug="admin-post").body, "متن")

        slide = self.client.post(
            reverse("admin:content_newsslide_add"),
            {
                "institute": self.psy.pk,
                "title": "اسلاید ادمین",
                "body": "",
                "link_url": "",
                "link_label": "",
                "sort_order": "3",
                "is_published": "on",
            },
        )
        self.assertEqual(slide.status_code, 302, slide.content[:500])
        self.assertEqual(NewsSlide.objects.get(title="اسلاید ادمین").sort_order, 3)

        service = self.client.post(
            reverse("admin:booking_servicetype_add"),
            {
                "institute": self.psy.pk,
                "name": "آنلاین",
                "slug": "admin-online",
                "modality": "online",
                "duration_minutes": "45",
                "price": "0",
                "buffer_minutes": "0",
                "sort_order": "0",
                "is_active": "on",
            },
        )
        self.assertEqual(service.status_code, 302, service.content[:500])
        self.assertTrue(ServiceType.objects.filter(institute=self.psy, slug="admin-online").exists())

    def test_enrollment_form_rejects_a_course_from_another_institute(self):
        course = Course.objects.create(
            institute=self.family,
            title="خانواده",
            slug="family-course",
            capacity=4,
            price=0,
        )
        student = User.objects.create_user(username="student", password="x")
        request = RequestFactory().get("/")
        request.user = self.root
        form_class = site._registry[Enrollment].get_form(request)
        form = form_class(
            data={
                "institute": self.psy.pk,
                "workshop": course.pk,
                "user": student.pk,
                "status": "pending_payment",
                "price_snapshot": "0",
                "payment_ref": "",
                "deposit_ledger_ref": "",
                "refund_ledger_ref": "",
                "cancellation_reason": "",
                "hold_expires_at_0": "",
                "hold_expires_at_1": "",
                "canceled_at_0": "",
                "canceled_at_1": "",
            }
        )
        self.assertFalse(form.is_valid())
        self.assertIn("workshop", form.errors)
        self.assertEqual(Enrollment.objects.count(), 0)

    def test_institute_admin_does_not_see_another_institutes_courses(self):
        Course.objects.create(
            institute=self.psy,
            title="روان",
            slug="psy-only",
            capacity=4,
            price=0,
        )
        Course.objects.create(
            institute=self.family,
            title="خانواده",
            slug="family-only",
            capacity=4,
            price=0,
        )
        staff = User.objects.create_user(username="family-admin", password="x", is_staff=True)
        grant_roles(user=staff, institute=self.family, roles=["admin"])
        staff.user_permissions.add(_perm("lms", "change_course"))
        self.client.force_login(staff)
        response = self.client.get(reverse("admin:lms_course_changelist"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "خانواده")
        self.assertNotContains(response, "روان")
        denied = self.client.post(
            reverse("admin:lms_course_add"),
            {
                "institute": self.psy.pk,
                "title": "دزدیده",
                "slug": "stolen",
                "description": "",
                "body_md": "",
                "instructor": "",
                "capacity": "1",
                "price": "0",
                "starts_at_0": "",
                "starts_at_1": "",
                "ends_at_0": "",
                "ends_at_1": "",
                "recording_url": "",
            },
        )
        self.assertNotEqual(denied.status_code, 302)
        self.assertFalse(Course.objects.filter(slug="stolen").exists())
