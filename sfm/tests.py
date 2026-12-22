from itertools import cycle

from django.test.client import Client
from django.urls import reverse
from model_bakery import baker
from sfm.models import CostCentre, MeasurementType, MeasurementValue, Quarter, SFMMetric

from ibms.models import FinancialYear
from ibms.tests import IbmsTestCase


class SfmViewsTest(IbmsTestCase):
    """Test that sfm application views render."""

    client = Client()

    def test_sfm_views_render(self):
        """Test that all the SFM views render."""
        self.client.login(username="admin", password="test")

        for view in ["outcome-entry", "output-upload", "output-report"]:
            url = reverse(f"sfm:{view}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)

    def test_sfm_views_req_auth(self):
        """Test that all the sfm views will redirect a non-auth'ed user."""
        self.client.logout()
        for view in ["outcome-entry", "output-upload", "output-report"]:
            url = reverse(f"sfm:{view}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 302)

    def test_sfm_output_report_validation(self):
        """Test sfm form validation errors."""
        self.client.login(username="admin", password="test")

        url = reverse("sfm:output-report")
        response = self.client.post(url)
        self.assertFormError(response.context["form"], "financial_year", "This field is required.")
        self.assertFormError(response.context["form"], "quarter", "This field is required.")
        self.assertFormError(response.context["form"], "cost_centre", "This field is required.")

    def test_sfm_ajax_endpoints(self):
        """Test sfm JSON endpoints for AJAX requests."""
        # For this, we need some dummy records.
        cost_centres = baker.make(CostCentre, _quantity=3, _fill_optional=True)
        fys = baker.make(FinancialYear, _quantity=3)
        metrics = baker.make(SFMMetric, _quantity=3, fy=cycle(fys))
        quarters = baker.make(Quarter, _quantity=3, fy=cycle(fys))
        measurement_types = baker.make(MeasurementType, _quantity=3)
        baker.make(
            MeasurementValue,
            _quantity=3,
            quarter=cycle(quarters),
            sfmMetric=cycle(metrics),
            measurementType=cycle(measurement_types),
            costCentre=cycle(cost_centres),
            _fill_optional=True,
        )

        self.client.login(username="admin", password="test")
        for endpoint in [
            "ajax_quarter",
            "ajax_outcome_financialyear",
            "ajax_sfmmetric_metricid",
            "ajax_measurementvalue",
        ]:
            url = reverse(f"sfm:{endpoint}")
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
