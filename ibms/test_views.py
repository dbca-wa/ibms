import os
from datetime import date

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test.client import Client
from django.urls import reverse

import ibms.mixer_faker_compat  # noqa: F401  -- must precede mixer import
from mixer.backend.django import mixer
from reversion.models import Version

from ibms.models import FinancialYear, GLPivDownload, IBMData
from ibms.tests import IbmsTestCase


class IbmsViewsTest(IbmsTestCase):
    """Test the ibms app views load ok."""

    client = Client()
    test_data_path = os.path.join("ibms", "test_data")

    def test_homepage_superuser(self):
        """Test homepage view contains required elements for a superuser"""
        url = reverse("site_home")
        self.client.login(username="admin", password="test")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "site_home.html")
        self.assertContains(response, 'id="superuser_upload"')

    def test_homepage_user(self):
        """Site homepage view should not contain some elements for a normal user"""
        url = reverse("site_home")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "site_home.html")
        self.assertNotContains(response, '<li id="superuser_upload">')

    def test_ibms_views_get(self):
        """Test that all the 'normal user' IBMS views respond"""
        for view in [
            "download",
            "download_enhanced",
            "code_update",
            "data_amendment_list",
        ]:
            url = reverse(f"ibms:{view}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)

    def test_ibms_views_req_auth(self):
        """Test that all the IBMS views will redirect a non-auth'ed user"""
        self.client.logout()
        for view in [
            "upload",
            "download",
            "download_enhanced",
            "code_update",
            "code_update_admin",
            "data_amendment_list",
        ]:
            url = reverse(f"ibms:{view}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)

    def test_superuser_views_redirect(self):
        """Test superuser-only views redirects normal users"""
        self.client.logout()
        self.client.login(username="testuser", password="test")
        for view in [
            "upload",
            "download_dept_program",
            "code_update_admin",
            "clearglpivot",
        ]:
            url = reverse(f"ibms:{view}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)

    def test_superuser_views_get(self):
        """Test superuser-only views load"""
        self.client.login(username="admin", password="test")
        for view in [
            "upload",
            "download_dept_program",
            "code_update_admin",
            "clearglpivot",
        ]:
            url = reverse(f"ibms:{view}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)

    def test_upload_ibmdata_ibmidentifier_uppercased(self):
        """Confirm that IBMData imported from CSV always has ibmIdentifier uppercased."""
        self.ibmdata.delete()
        url = reverse("ibms:upload")
        # Build a CSV whose ibmIdentifier column is intentionally lowercase/mixed-case.
        csv_content = (
            "ibmIdentifier,costCentre,account,service,activity,project,job,"
            "budgetArea,projectSponsor,regionalSpecificInfo,servicePriorityID,"
            "annualWPInfo,priorityActionNo,priorityLevel,marineKPI,regionProject,regionDescription\r\n"
            "418-01-12-gc2-gas1-945,418,01,12,gc2,gas1,945,Test Area,Test Sponsor,,,,,,,Test Project,Test Description\r\n"
            "419-01-24-Cc1-2910-p91,419,01,24,Cc1,2910,p91,Test Area 2,Test Sponsor 2,,,,,,,Test Project 2,Test Description 2\r\n"
        )
        upload = SimpleUploadedFile("ibmdata_upload.csv", csv_content.encode("utf-8"), content_type="text/csv")
        resp = self.client.post(url, data={"upload_file_type": "ibm_data", "upload_file": upload, "financial_year": "2024/25"}, follow=True)
        self.assertEqual(resp.status_code, 200)
        for ibmdata in IBMData.objects.all():
            self.assertEqual(
                ibmdata.ibmIdentifier, ibmdata.ibmIdentifier.upper(), f"ibmIdentifier '{ibmdata.ibmIdentifier}' is not uppercased"
            )

    def test_clear_glpivot_post(self):
        """Test the superuser-only view to clear GLPivDownload data for a given financial year."""
        self.client.login(username="admin", password="test")
        # Start with some GLPivDownload data.
        mixer.blend(GLPivDownload, fy=self.fy)
        self.assertTrue(GLPivDownload.objects.exists())
        url = reverse("ibms:clearglpivot")
        resp = self.client.post(url, data={"financial_year": self.fy.financialYear}, follow=True)
        self.assertEqual(resp.status_code, 200)
        # Conclude with no GLPivDownload data.
        self.assertFalse(GLPivDownload.objects.exists())

    def test_upload_view_glpivot_fk_links(self):
        """Following upload of GL pivot download data, confirm that a FK link to IBM data records are made."""
        url = reverse("ibms:upload")
        # Upload IBMData and GLPivDownload records.
        with open(os.path.join(self.test_data_path, "ibmdata_upload_test.csv"), "rb") as test_data:
            upload = SimpleUploadedFile("ibmdata_upload.csv", test_data.read())
            _ = self.client.post(
                url, data={"upload_file_type": "ibm_data", "upload_file": upload, "financial_year": "2024/25"}, follow=True
            )
        with open(os.path.join(self.test_data_path, "glpivot_upload_test.csv"), "rb") as test_data:
            upload = SimpleUploadedFile("glpivot_upload.csv", test_data.read())
            _ = self.client.post(
                url, data={"upload_file_type": "gl_pivot_download", "upload_file": upload, "financial_year": "2024/25"}, follow=True
            )
        # All of the GLPivDownload objects will have a FK link to the matching IBMData objects.
        for gl in GLPivDownload.objects.all():
            self.assertTrue(gl.ibmdata)

    def test_ibms_ajax_endpoints(self):
        """Test that the IBMS AJAX endpoints work"""
        for _ in range(20):
            mixer.blend(GLPivDownload, codeID=self.ibmdata.ibmIdentifier[0:29], downloadPeriod=date.today().strftime("%d/%m/%Y"))

        for endpoint in [
            "ajax_glpivdownload_financialyear",
            "ajax_ibmdata_costcentre",
            "ajax_glpivdownload_costcentre",
            "ajax_glpivdownload_regionbranch",
            "ajax_ibmdata_service",
            "ajax_ibmdata_project",
            "ajax_ibmdata_job",
            "ajax_ibmdata_budgetarea",
            "ajax_ibmdata_projectsponsor",
            "ajax_glpivdownload_division",
            "ajax_mappings",
        ]:
            url = reverse(f"ibms:{endpoint}")
            response = self.client.get(url, {"financialYear": self.fy.financialYear})
            self.assertEqual(response.status_code, 200)


class ClearGLPivotViewTest(IbmsTestCase):
    """Tests for ClearGLPivotView form submission and deletion behavior."""

    client = Client()

    def setUp(self):
        super().setUp()
        self.client.login(username="admin", password="test")

    def test_clear_glpivot_delete_count_message(self):
        """Clear GLPivot should show success message with correct count"""
        # Create multiple GLPivDownload records
        mixer.blend(GLPivDownload, fy=self.fy)
        mixer.blend(GLPivDownload, fy=self.fy)
        mixer.blend(GLPivDownload, fy=self.fy)

        url = reverse("ibms:clearglpivot")
        response = self.client.post(url, data={"financial_year": self.fy.financialYear, "confirm": "Confirm"}, follow=True)

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Deleted 3 GL Pivot entries")

    def test_clear_glpivot_cancel_button_redirects(self):
        """Clear GLPivot cancel button should not delete records"""
        mixer.blend(GLPivDownload, fy=self.fy)
        mixer.blend(GLPivDownload, fy=self.fy)

        initial_count = GLPivDownload.objects.count()

        url = reverse("ibms:clearglpivot")
        response = self.client.post(url, data={"financial_year": self.fy.financialYear, "cancel": "Cancel"}, follow=True)

        # Should redirect without deleting
        self.assertEqual(response.status_code, 200)
        self.assertEqual(GLPivDownload.objects.count(), initial_count)

    def test_clear_glpivot_only_fy_records_deleted(self):
        """Clear GLPivot should only delete records for selected FY"""
        # Create records for current FY
        mixer.blend(GLPivDownload, fy=self.fy)
        mixer.blend(GLPivDownload, fy=self.fy)

        # Create records for different FY
        other_fy = mixer.blend(FinancialYear, financialYear="2023/24")
        mixer.blend(GLPivDownload, fy=other_fy)

        url = reverse("ibms:clearglpivot")
        response = self.client.post(url, data={"financial_year": self.fy.financialYear, "confirm": "Confirm"}, follow=True)

        # Only 2 records (current FY) should be deleted, 1 (other FY) remains
        self.assertEqual(GLPivDownload.objects.count(), 1)
        self.assertTrue(GLPivDownload.objects.filter(fy=other_fy).exists())

    def test_clear_glpivot_nonuser_permission_denied(self):
        """Non-superuser should be denied access to clear GLPivot"""
        self.client.logout()
        self.client.login(username="testuser", password="test")

        mixer.blend(GLPivDownload, fy=self.fy)

        url = reverse("ibms:clearglpivot")
        response = self.client.post(url, data={"financial_year": self.fy.financialYear}, follow=True)

        # Record should not be deleted
        self.assertTrue(GLPivDownload.objects.exists())


class UploadViewTest(IbmsTestCase):
    """Tests for UploadView file validation and processing."""

    client = Client()
    test_data_path = os.path.join("ibms", "test_data")

    def setUp(self):
        super().setUp()
        self.client.login(username="admin", password="test")

    def test_upload_nonuser_permission_denied(self):
        """Non-superuser should be denied access to upload"""
        self.client.logout()
        self.client.login(username="testuser", password="test")

        url = reverse("ibms:upload")
        response = self.client.get(url)

        # Should redirect with error message
        self.assertEqual(response.status_code, 302)


class DataAmendmentListViewTest(IbmsTestCase):
    """Tests for DataAmendmentListView filtering and pagination."""

    client = Client()

    def setUp(self):
        super().setUp()
        # Create multiple IBMData records for different cost centres
        for i in range(5):
            mixer.blend(
                IBMData,
                fy=self.fy,
                ibmIdentifier=f"TEST_{i:03d}",
                costCentre=f"{i:03d}",
            )

    def test_data_amendment_list_get(self):
        """DataAmendmentListView should display list of amendments"""
        url = reverse("ibms:data_amendment_list")
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)

    def test_data_amendment_list_contains_ibmdata(self):
        """DataAmendmentListView should contain IBMData objects"""
        ibmdata = IBMData.objects.first()
        url = reverse("ibms:data_amendment_list")
        response = self.client.get(url, {"cost_centre": ibmdata.costCentre})
        # Should contain IBMData records
        self.assertContains(response, ibmdata.ibmIdentifier)


class CodeUpdateCreateViewTest(IbmsTestCase):
    """Tests for CodeUpdateCreateView creating IBMData records."""

    client = Client()

    def setUp(self):
        super().setUp()
        mixer.blend(GLPivDownload, fy=self.fy, costCentre="999")

    def test_code_update_create_sets_modifier_and_creates_revision(self):
        """CodeUpdateCreateView should set the modifier and create an initial revision on successful creation."""
        url = reverse("ibms:code_update")
        response = self.client.post(
            url,
            data={
                "fy": self.fy.financialYear,
                "costCentre": "999",
                "account": 1,
                "service": "12",
                "activity": "AB1",
                "project": "AAAA",
                "job": "ABC",
                "budgetArea": "Operations",
            },
        )

        self.assertEqual(response.status_code, 302)
        ibmdata = IBMData.objects.filter(modifier=self.user).get()
        self.assertEqual(ibmdata.modifier, self.user)

        versions = Version.objects.get_for_object(ibmdata)
        self.assertEqual(versions.count(), 1)
        version = versions.get()
        self.assertEqual(version.revision.comment, f"{ibmdata} created via code update form")
        self.assertEqual(version.revision.user, self.user)


class DataAmendmentUpdateViewTest(IbmsTestCase):
    """Tests for DataAmendmentUpdateView permissions and submission."""

    client = Client()
    test_data_path = os.path.join("ibms", "test_data")

    def setUp(self):
        super().setUp()
        self.other_user = self._create_user("otheruser")

        # Create IBMData that user can amend
        self.ibmdata_to_amend = mixer.blend(
            IBMData,
            fy=self.fy,
            ibmIdentifier="AMEND_001",
            costCentre="999",
            account=99,
            service=99,
            activity="ABC",
            project="1234",
            job="123",
            servicePriorityID="Fire-01",
        )

    def test_data_amendment_update_get(self):
        """DataAmendmentUpdateView should return form for logged-in user"""
        url = reverse("ibms:data_amendment_update", kwargs={"pk": self.ibmdata_to_amend.pk})
        response = self.client.get(url)

        self.assertEqual(response.status_code, 200)

    def test_data_amendment_list_filter(self):
        """Test that the DataAmendmentList view returns filtered records"""
        url = reverse("ibms:data_amendment_list")
        response = self.client.get(url, {"cost_centre": "999"})
        self.assertContains(response, self.ibmdata.ibmIdentifier)

    def test_data_amendment_list_rule_budgetarea(self):
        """Test the DataAmendmentList view business rule: filter out blank budgetArea"""
        ibmdata2 = mixer.blend(IBMData, fy=self.fy, costCentre="999", budgetArea="", activity="AB1", projectSponsor=self.fake.name())
        url = reverse("ibms:data_amendment_list")
        response = self.client.get(url, {"cost_centre": "999"})
        # The new IBMData record shouldn't be in the response.
        self.assertNotContains(response, ibmdata2.ibmIdentifier)
        self.assertContains(response, self.ibmdata.ibmIdentifier)

    def test_data_amendment_list_rule_dj0(self):
        """Test the DataAmendmentList view business rule: filter out activity DJ0"""
        ibmdata2 = mixer.blend(IBMData, fy=self.fy, costCentre="999", activity="DJ0", projectSponsor=self.fake.name())
        url = reverse("ibms:data_amendment_list")
        response = self.client.get(url, {"cost_centre": "999"})
        self.assertNotContains(response, ibmdata2.ibmIdentifier)
        self.assertContains(response, self.ibmdata.ibmIdentifier)

    def test_data_amendment_update_cancel(self):
        """Test the cancelling the DataAmendmentUpdate view redirects to the list view"""
        url = reverse("ibms:data_amendment_update", kwargs={"pk": self.ibmdata.pk})
        resp = self.client.post(url, {"cancel": "Cancel"})
        self.assertEqual(resp.status_code, 302)
        self.assertRedirects(resp, reverse("ibms:data_amendment_list"))

    def test_data_amendment_update_post(self):
        """Test that the DataAmendmentUpdate view responds correctly to a POST request"""
        url = reverse("ibms:data_amendment_update", kwargs={"pk": self.ibmdata.pk})
        response = self.client.post(url, {"budgetArea": "Operations"})
        self.assertEqual(response.status_code, 302)
        ibmdata = IBMData.objects.first()
        self.assertEqual(ibmdata.budgetArea, "Operations")

    def test_data_amendment_update_creates_revision(self):
        """DataAmendmentUpdateView should create an audit trail (versions) via django-reversion"""
        url = reverse("ibms:data_amendment_update", kwargs={"pk": self.ibmdata_to_amend.pk})
        response = self.client.post(
            url,
            data={
                "budgetArea": "Updated budget area",
                "projectSponsor": "Updated project sponsor",
                "regionalSpecificInfo": "Updated info",
                "servicePriorityID": "Fire-01",
                "annualWPInfo": "Updated WP info",
            },
            follow=True,
        )
        self.assertEqual(response.status_code, 200)
        # Object should now have versions saved.
        versions = Version.objects.get_for_object(self.ibmdata_to_amend)
        self.assertEqual(versions.count(), 1)
