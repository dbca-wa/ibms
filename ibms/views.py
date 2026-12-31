import json
import logging
import os

from azure.storage.blob import BlobServiceClient
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.mixins import LoginRequiredMixin
from django.core.exceptions import FieldDoesNotExist
from django.db import connection
from django.http import HttpResponse, HttpResponseBadRequest, QueryDict, StreamingHttpResponse
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode
from django.views.generic import CreateView, ListView, TemplateView, UpdateView
from django.views.generic.detail import BaseDetailView
from django.views.generic.edit import FormMixin, FormView
from reversion import create_revision, set_comment, set_user
from reversion.views import RevisionMixin
from xlrd import open_workbook
from xlutils.copy import copy as copy_xl

from ibms.forms import (
    ClearGLPivotForm,
    CodeUpdateCreateForm,
    DownloadForm,
    IbmDataFilterForm,
    IbmDataForm,
    ManagerCodeUpdateForm,
    UploadForm,
)
from ibms.models import FinancialYear, GLPivDownload, IBMData, NCServicePriority, PVSServicePriority, SFMServicePriority
from ibms.reports import code_update_report, download_report
from ibms.tasks import process_uploaded_csv
from ibms.utils import get_download_period

LOGGER = logging.getLogger("ibms")


class SiteHomeView(LoginRequiredMixin, TemplateView):
    """Static template view for the site homepage."""

    template_name = "site_home.html"
    http_method_names = ["get", "head", "options"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.is_superuser:
            context["superuser"] = True
        context["page_title"] = f"{settings.SITE_ACRONYM} | Home"
        context["title"] = "HOME"
        context["managers"] = settings.MANAGERS
        return context


class IbmsFormView(LoginRequiredMixin, FormView):
    """Base FormView class, to set common context variables."""

    template_name = "ibms/form.html"
    http_method_names = ["get", "post", "head", "options"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["download_period"] = get_download_period()
        if self.request.user.is_superuser:
            context["superuser"] = True
        return context


class ClearGLPivotView(IbmsFormView):
    """A basic function for admins to clear all GL Pivot entries for a financial year (superusers only)."""

    form_class = ClearGLPivotForm

    def dispatch(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(self.request, "You are not authorised to carry out this operation")
            return redirect(self.get_success_url())
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"{settings.SITE_ACRONYM} | Clear GL Pivot entries"
        context["title"] = "CLEAR GL PIVOT ENTRIES"
        return context

    def get_success_url(self):
        return reverse("site_home")

    def form_valid(self, form):
        if self.request.POST.get("cancel"):
            return redirect(self.get_success_url())

        # Raw SQL is used here deliberately for performance — the ORM .delete() loads all objects
        # into memory before deleting, whereas raw SQL issues a single DELETE statement directly.
        # The parameterised query prevents SQL injection. noqa: S611
        fy = form.cleaned_data["financial_year"]
        count = GLPivDownload.objects.filter(fy=fy).count()
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM ibms_glpivdownload WHERE fy_id = %s", [fy.financialYear])

        messages.success(self.request, f"Deleted {count} GL Pivot entries for {fy}")

        return super().form_valid(form)


class UploadView(IbmsFormView):
    """Superuser-only view: function to stream the uploaded CSV directly to Azure Blob Storage
    instead of processing it locally. Requires the AZURE_STORAGE_CONNECTION_STRING
    environment variable to be set. AZURE_STORAGE_CONTAINER_NAME must also be
    defined in settings.
    """

    form_class = UploadForm

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"{settings.SITE_ACRONYM} | Upload"
        context["title"] = "UPLOAD"
        return context

    def get_success_url(self):
        return reverse("ibms:upload")

    def get(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(self.request, "You do not have permission to use this function.")
            return redirect("site_home")
        return super().get(request, *args, **kwargs)

    def form_valid(self, form):
        fy = form.cleaned_data["financial_year"]
        file_type = form.cleaned_data["upload_file_type"]
        upload_file = form.cleaned_data["upload_file"]
        connection_string = os.environ.get("AZURE_STORAGE_CONNECTION_STRING")
        if not connection_string:
            messages.error(self.request, "Azure Storage is not configured. Please contact an administrator.")
            return self.form_invalid(form)

        blob_name = upload_file.name

        try:
            blob_service = BlobServiceClient.from_connection_string(connection_string)
            container_name = settings.AZURE_STORAGE_CONTAINER_NAME
            blob_client = blob_service.get_blob_client(container=container_name, blob=blob_name)
            # Stream the uploaded file directly to blob storage chunk by chunk to avoid
            # loading the entire file into memory.
            blob_client.upload_blob(upload_file, overwrite=True)
        except Exception as e:
            LOGGER.exception(f"Failed to upload blob {blob_name}: {e}")
            messages.error(self.request, f"Upload failed: {blob_name}")
            return self.form_invalid(form)

        messages.success(self.request, f"File uploaded successfully ({blob_name}). Notification will be sent when processing is complete.")
        # User email notifications (success/failure) take place in the task.
        process_uploaded_csv.enqueue(blob_name, fy.financialYear, file_type, self.request.user.username)
        return super().form_valid(form)


class DownloadView(IbmsFormView):
    template_name = "ibms/download.html"
    form_class = DownloadForm

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()
        kwargs.update({"request": self.request})
        return kwargs

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"{settings.SITE_ACRONYM} | Download"
        context["title"] = "DOWNLOAD"
        return context

    def get_success_url(self):
        return reverse("ibms:download")

    def form_valid(self, form):
        d = form.cleaned_data
        glpiv_qs = GLPivDownload.objects.filter(fy=d["financial_year"])

        if d.get("cost_centre", None):
            glpiv_qs = glpiv_qs.filter(costCentre=d["cost_centre"])
        elif d.get("region", None):
            glpiv_qs = glpiv_qs.filter(regionBranch=d["region"])
        elif d.get("division", None):
            glpiv_qs = glpiv_qs.filter(division=d["division"])

        response = StreamingHttpResponse(download_report(glpiv_qs), content_type="text/csv")
        response["Content-Disposition"] = "attachment; filename=ibms_data_download.csv"
        return response


class DownloadEnhancedView(DownloadView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"{settings.SITE_ACRONYM} | Enhanced Download"
        context["title"] = "ENHANCED DOWNLOAD"
        return context

    def get_success_url(self):
        return reverse("ibms:download_enhanced")

    def form_valid(self, form):
        d = form.cleaned_data
        glpiv_qs = GLPivDownload.objects.filter(fy=d["financial_year"])
        if d.get("cost_centre", None):
            glpiv_qs = glpiv_qs.filter(costCentre=d["cost_centre"])
        elif d.get("region", None):
            glpiv_qs = glpiv_qs.filter(regionBranch=d["region"])
        elif d.get("division", None):
            glpiv_qs = glpiv_qs.filter(division=d["division"])

        response = StreamingHttpResponse(download_report(glpiv_qs, enhanced=True), content_type="text/csv")
        response["Content-Disposition"] = "attachment; filename=ibms_data_enhanced_download.csv"
        return response


class DownloadDeptProgramView(DownloadView):
    """Download Department Programs view, for superusers only."""

    def get(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(self.request, "You do not have permission to use this function.")
            return redirect("site_home")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"{settings.SITE_ACRONYM} | Download Department Programs"
        context["title"] = "DOWNLOAD DEPARTMENT PROGRAMS"
        return context

    def get_success_url(self):
        return reverse("ibms:download_dept_program")

    def form_valid(self, form):
        d = form.cleaned_data
        glpiv_qs = GLPivDownload.objects.filter(fy=d["financial_year"])

        if d.get("cost_centre", None):
            glpiv_qs = glpiv_qs.filter(costCentre=d["cost_centre"])
        elif d.get("region", None):
            glpiv_qs = glpiv_qs.filter(regionBranch=d["region"])
        elif d.get("division", None):
            glpiv_qs = glpiv_qs.filter(division=d["division"])

        response = StreamingHttpResponse(download_report(glpiv_qs, enhanced=True, dept_programs=True), content_type="text/csv")
        response["Content-Disposition"] = "attachment; filename=ibms_department_program_download.csv"
        return response


class CodeUpdateView(LoginRequiredMixin, TemplateView):
    template_name = "ibms/code_update.html"
    http_method_names = ["get", "head", "options"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.is_superuser:
            context["superuser"] = True
        context["download_period"] = get_download_period()
        context["page_title"] = f"{settings.SITE_ACRONYM} | Code update"
        context["title"] = "CODE UPDATE"
        return context


class CodeUpdateAdminView(IbmsFormView):
    """Code Update view for superusers only."""

    template_name = "ibms/code_update_admin.html"
    form_class = ManagerCodeUpdateForm
    http_method_names = ["get", "post", "head", "options"]

    def get(self, request, *args, **kwargs):
        if not request.user.is_superuser:
            messages.error(self.request, "You do not have permission to use this function.")
            return redirect("site_home")
        return super().get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["page_title"] = f"{settings.SITE_ACRONYM} | Code update"
        context["title"] = "CODE UPDATE (ADMIN)"
        return context

    def get_success_url(self):
        return reverse("ibms:code_update")

    def form_valid(self, form):
        fy = form.cleaned_data["financial_year"]
        ibm = IBMData.objects.filter(fy=fy).select_related("fy")
        gl = GLPivDownload.objects.filter(fy=fy).select_related("fy")

        # CC limits both the querysets.
        cc = self.request.POST.get("cost_centre")
        if cc:
            gl = gl.filter(costCentre=cc)
            ibm = ibm.filter(costCentre=cc)

        # Filter GLPivot to resource < 4000
        gl = gl.filter(resource__lt=4000)

        # Exclude service 11 from GLPivDownload queryset.
        gl = gl.exclude(service=11)

        # Superuser must specify DJ0 or non-DJ0 activities only.
        # Business rule: for normal users, include any line items that are
        # activity 'DJ0', EXCEPT where service is 42, 43 or 75.
        # For superusers, do the opposite (include activity DJ0 items ONLY if
        # service is 42, 43 or 75).
        if self.request.user.is_superuser and "report_type" in form.cleaned_data:
            if form.cleaned_data["report_type"] == "dj0":
                gl = gl.filter(activity="DJ0")
                gl = gl.filter(service__in=[42, 43, 75])
                gl = gl.filter(account__in=[1, 2, 4, 42])
            else:  # Non-DJ0.
                gl = gl.exclude(activity="DJ0")
                gl = gl.filter(account__in=[1, 2, 42])
        else:
            # Business rule: for CC 531 only, include accounts 1, 2, 6 & 42.
            if cc and cc == "531":
                gl = gl.filter(account__in=[1, 2, 6, 42])
            else:
                gl = gl.filter(account__in=[1, 2, 42])
            gl = gl.exclude(activity="DJ0", service__in=[42, 43, 75])

        # Filter by codeID: EXCLUDE objects with a codeID that matches any
        # IBMData object's ibmIdentifier for the same FY.
        code_ids = set(ibm.values_list("ibmIdentifier", flat=True))
        gl = gl.exclude(codeID__in=code_ids).order_by("codeID")
        gl_codeids = sorted(set(gl.values_list("codeID", flat=True)))

        # Service priority checkboxes.
        nc_sp = NCServicePriority.objects.filter(fy=fy, categoryID__in=form.cleaned_data["ncChoice"]).order_by("servicePriorityNo")
        pvs_sp = PVSServicePriority.objects.filter(fy=fy, categoryID__in=form.cleaned_data["pvsChoice"]).order_by("servicePriorityNo")
        fm_sp = SFMServicePriority.objects.filter(fy=fy, categoryID__in=form.cleaned_data["fmChoice"]).order_by("servicePriorityNo")

        # Style & populate the workbook.
        fpath = os.path.join(settings.STATIC_ROOT, "excel", "ibms_codeupdate_base.xls")
        excel_template = open_workbook(fpath, formatting_info=True, on_demand=True)
        workbook = copy_xl(excel_template)
        code_update_report(excel_template, workbook, gl, gl_codeids, nc_sp, pvs_sp, fm_sp, ibm)

        response = HttpResponse(content_type="application/vnd.ms-excel")
        response["Content-Disposition"] = "attachment; filename=ibms_exceptions.xls"
        workbook.save(response)  # Save the Excel workbook contents to the response.
        return response


class JSONResponseMixin:
    """View mixin to return a JSON response to requests."""

    http_method_names = ["get", "head", "options"]

    def render_to_response(self, context):
        "Returns a JSON response containing 'context' as payload"
        return self.get_json_response(self.convert_context_to_json(context))

    def get_json_response(self, content, **httpresponse_kwargs):
        "Construct an `HttpResponse` object."
        response = HttpResponse(content, content_type="application/json", **httpresponse_kwargs)
        # Include CSP headers in response.
        response["X-Content-Type-Options"] = "nosniff"
        response["X-Frame-Options"] = "DENY"
        return response

    def convert_context_to_json(self, context):
        "Convert the context dictionary into a JSON object"
        return json.dumps(context)


class ServicePriorityMappingJSON(LoginRequiredMixin, JSONResponseMixin, BaseDetailView):
    """View to return a filtered list of mappings.
    Cannot use below as we require multiple fields without PKs
    """

    model = None
    fieldname = None
    return_pk = False
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        try:
            for fieldname in self.fieldname.split(", "):
                self.model._meta.get_field(fieldname)
        except ValueError:
            return HttpResponseBadRequest(f"Invalid field name: {self.fieldname}")
        r = self.model.objects.all()
        if request.GET.get("financialYear", None):
            r = r.filter(fy=request.GET["financialYear"])
        if request.GET.get("costCentreNo", None):
            r = r.filter(costCentreNo=request.GET["costCentreNo"])
        choices = []
        r = r.distinct()
        try:
            res = r.get()
        except self.model.DoesNotExist:
            return HttpResponse("Query returns empty.")
        for fieldname in self.fieldname.split(", "):
            choice_val = getattr(res, fieldname)
            choices.append(choice_val)
        context = {"choices": choices}
        return self.render_to_response(context)


class IbmsModelFieldJSON(LoginRequiredMixin, JSONResponseMixin, BaseDetailView):
    """View to return a filtered list of distinct values from a
    defined field for a defined model type, suitable for inserting
    into a select list.
    Used to update select lists via AJAX.
    """

    model = None
    fieldname = None
    return_pk = False
    http_method_names = ["get", "head", "options"]

    def get(self, request, *args, **kwargs):
        # Sanity check: if the model hasn't got that field, return a
        # HTTPResponseBadRequest response.
        try:
            self.model._meta.get_field(self.fieldname)
        except FieldDoesNotExist:
            return HttpResponseBadRequest(f"Invalid field name: {self.fieldname}")

        qs = self.model.objects.all()
        if request.GET.get("financialYear", None):
            qs = qs.filter(fy__financialYear=request.GET["financialYear"])
        if request.GET.get("costCentre", None):
            qs = qs.filter(costCentre=request.GET["costCentre"])
        if request.GET.get("service", None):
            qs = qs.filter(service=request.GET["service"])

        if request.GET.get("regionBranch", None):
            if self.model == IBMData and request.GET.get("financialYear", None):
                # As regionBranch is a field on GLPivDownload, we obtain the set of CC values for the given FY,
                # then use those values to filter the IBMData queryset.
                fy = FinancialYear.objects.get(financialYear=request.GET["financialYear"])
                cost_centres = set(
                    GLPivDownload.objects.filter(fy=fy, regionBranch=self.request.GET["regionBranch"]).values_list("costCentre", flat=True)
                )
                qs = qs.filter(costCentre__in=cost_centres)
            else:
                qs = qs.filter(regionBranch=request.GET["regionBranch"])

        # If we're not after PKs, then we need to reduce the qs to distinct values.
        # Limit to 500 distinct results to prevent unbounded responses on large tables.
        if not self.return_pk:
            qs = qs.distinct(self.fieldname)[:500]
        choices = []
        for obj in qs:
            # Choice value
            if self.return_pk:
                choice_val = obj.pk
            else:
                choice_val = getattr(obj, self.fieldname)

            # Choice display
            if self.fieldname == "service":
                choice_disp = obj.get_service_display()
            elif self.fieldname == "project":
                choice_disp = obj.get_project_display()
            else:
                choice_disp = getattr(obj, self.fieldname)

            choices.append([choice_disp, choice_val])

        context = {"choices": choices}
        return self.render_to_response(context)


class DataAmendmentList(LoginRequiredMixin, FormMixin, ListView):
    model = IBMData
    http_method_names = ["get", "head", "options"]
    form_class = IbmDataFilterForm
    template_name = "ibms/data_amendment_list.html"
    paginate_by = 1000  # Precaution: set an upper bound on a queryset that returns data. We should never exceed this.

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()

        # Check for any preserved filters.
        for key in [
            "financial_year",
            "cost_centre",
            "region",
            "service",
            "budget_area",
            "project",
            "job",
            "project_sponsor",
        ]:
            if self.request.GET.get(key, None):
                kwargs["initial"][key] = self.request.GET[key]

        # Always provide a default FY.
        if "financial_year" not in self.request.GET:
            fy = FinancialYear.objects.order_by("-financialYear").first()
            kwargs["initial"]["financial_year"] = fy.financialYear

        return kwargs

    def get_preserved_filters(self, request):
        filters = {}

        for k in ["cost_centre", "region", "budget_area", "project_sponsor", "service", "project", "job"]:
            if request.GET.get(k):
                filters[k] = request.GET[k]

        if filters:
            # Instantiate a QueryDict and use that to return a URL-encoded string.
            list_filters = QueryDict("", mutable=True)
            list_filters.update(filters)
            return urlencode({"_changelist_filters": list_filters.urlencode()})

        return ""

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.is_superuser:
            context["superuser"] = True
        context["javascript_context"] = {
            "ajax_ibmdata_budgetarea_url": reverse("ibms:ajax_ibmdata_budgetarea"),
            "ajax_ibmdata_projectsponsor_url": reverse("ibms:ajax_ibmdata_projectsponsor"),
            "ajax_ibmdata_service_url": reverse("ibms:ajax_ibmdata_service"),
            "ajax_ibmdata_project_url": reverse("ibms:ajax_ibmdata_project"),
            "ajax_ibmdata_job_url": reverse("ibms:ajax_ibmdata_job"),
        }
        context["download_period"] = get_download_period()
        context["page_title"] = f"{settings.SITE_ACRONYM} | Data amendment"
        context["title"] = "DATA AMENDMENT"
        context["object_count"] = self.get_queryset().count()
        context["preserved_filters"] = self.get_preserved_filters(self.request)
        return context

    def get_queryset(self):

        # Financial year (in operation, we don't allow end-users to change this and default to the current FY)
        if self.request.GET.get("financial_year"):
            fy = FinancialYear.objects.get(financialYear=self.request.GET["financial_year"])
        else:
            # Filter by the newest financial year.
            fy = FinancialYear.objects.order_by("-financialYear").first()

        qs = IBMData.objects.filter(fy=fy)

        # Short-circuit: if we don't have either CC or region/branch filters, return an empty queryset.
        if not (self.request.GET.get("cost_centre", None) or self.request.GET.get("region", None)):
            return qs.none()

        # Business rule: exclude activity == "DJ0".
        qs = qs.exclude(activity="DJ0")
        # Business rule: exclude records with an empty budgetArea.
        qs = qs.exclude(budgetArea="")

        # Cost centre
        if self.request.GET.get("cost_centre", None):
            # Validate the cost_centre value that was passed in.
            cost_centre = self.request.GET["cost_centre"]
            valid_cc_set = IBMData.objects.values_list("costCentre", flat=True).distinct()
            if cost_centre not in valid_cc_set:
                raise ValueError("Invalid cost centre")
            qs = qs.filter(costCentre=cost_centre)

        # Region/branch
        if self.request.GET.get("region", None):
            # As regionBranch is a field on GLPivDownload, we obtain the set of CC values for the given FY,
            # then use those values to filter the IBMData queryset.
            region_branch = self.request.GET["region"]
            cost_centres = GLPivDownload.objects.filter(fy=fy, regionBranch=region_branch).values_list("costCentre", flat=True).distinct()
            qs = qs.filter(costCentre__in=cost_centres)

        # Service
        if self.request.GET.get("service", None):
            # Validate the service value that was passed in.
            service = self.request.GET["service"]
            valid_service_set = IBMData.objects.values_list("service", flat=True).distinct()
            if service not in valid_service_set:
                raise ValueError("Invalid service")
            qs = qs.filter(service=service)

        # Project
        if self.request.GET.get("project", None):
            # Validate the project value that was passed in.
            project = self.request.GET["project"]
            valid_project_set = IBMData.objects.values_list("project", flat=True).distinct()
            if project not in valid_project_set:
                raise ValueError("Invalid project")
            qs = qs.filter(project=project)

        # Job
        if self.request.GET.get("job", None):
            # Validate the job value that was passed in.
            job = self.request.GET["job"]
            valid_job_set = IBMData.objects.values_list("job", flat=True).distinct()
            if job not in valid_job_set:
                raise ValueError("Invalid job")
            qs = qs.filter(job=job)

        # Budget area
        if self.request.GET.get("budget_area", None):
            # Validate the budget_area value that was passed in.
            budget_area = self.request.GET["budget_area"]
            valid_budget_set = IBMData.objects.values_list("budgetArea", flat=True).distinct()
            if budget_area not in valid_budget_set:
                raise ValueError("Invalid budget area")
            qs = qs.filter(budgetArea=budget_area)

        # Project sponsor
        if self.request.GET.get("project_sponsor", None):
            # Validate the project_sponsor value that was passed in.
            project_sponsor = self.request.GET["project_sponsor"]
            valid_sponsor_set = IBMData.objects.values_list("projectSponsor", flat=True).distinct()
            if project_sponsor not in valid_sponsor_set:
                raise ValueError("Invalid project sponsor")
            qs = qs.filter(projectSponsor=project_sponsor)

        return qs.order_by("ibmIdentifier").select_related("fy")


class DataAmendmentUpdate(RevisionMixin, UpdateView):
    """An edit view to allow users to make changes to individual IBMData objects.
    At present, no additional authorisation checks are performed (all users can edit all records).
    """

    model = IBMData
    form_class = IbmDataForm
    http_method_names = ["get", "post", "head", "options"]
    template_name = "ibms/data_amendment_update.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        obj = self.get_object()
        if self.request.user.is_superuser:
            context["superuser"] = True
        context["page_title"] = f"{settings.SITE_ACRONYM} | Edit IBM data {obj.ibmIdentifier}"
        context["title"] = f"EDIT IBM DATA {obj.ibmIdentifier}"
        return context

    def get_form_kwargs(self):
        # Set default values in some non-editable form fields for display purposes.
        kwargs = super().get_form_kwargs()
        obj = self.get_object()
        kwargs["initial"]["account"] = obj.get_account_display()
        kwargs["initial"]["service"] = obj.get_service_display()
        kwargs["initial"]["project"] = obj.get_project_display()
        kwargs["initial"]["job"] = obj.get_job_display()
        return kwargs

    def get_success_url(self):
        if self.request.GET.get("_changelist_filters"):
            filters = self.request.GET.get("_changelist_filters")
            return reverse("ibms:data_amendment_list") + f"?{filters}"
        return reverse("ibms:data_amendment_list")

    def post(self, request, *args, **kwargs):
        if request.POST.get("cancel", None):
            return redirect(self.get_success_url())
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        obj = self.get_object()
        obj.modifier = self.request.user
        messages.success(self.request, f"{obj.ibmIdentifier} ({obj.fy}) was amended successfully")
        set_comment(f"{obj.ibmIdentifier} ({obj.fy}) amended in the update form")
        # Find any matching GLPivDownload records and set the FK link.
        for glpiv in GLPivDownload.objects.filter(fy=obj.fy, codeID=obj.ibmIdentifier, ibmdata__isnull=True):
            glpiv.save()
        return super().form_valid(form)


class CodeUpdateCreateView(LoginRequiredMixin, CreateView):
    """A create view to allow users to manually generate an IBMData object via a form."""

    model = IBMData
    form_class = CodeUpdateCreateForm
    http_method_names = ["get", "post", "head", "options"]
    template_name = "ibms/code_update_create.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        if self.request.user.is_superuser:
            context["superuser"] = True
        context["download_period"] = get_download_period()
        context["page_title"] = f"{settings.SITE_ACRONYM} | Code update"
        context["title"] = "CODE UPDATE"
        # Additional context injected to the template for JavaScript UI.
        context["javascript_context"] = {
            "ajax_ibmdata_budgetarea_url": reverse("ibms:ajax_ibmdata_budgetarea"),
        }
        return context

    def get_form_kwargs(self):
        kwargs = super().get_form_kwargs()

        # Always provide a default FY.
        if "financial_year" not in self.request.GET:
            fy = FinancialYear.objects.order_by("-financialYear").first()
            kwargs["initial"]["financial_year"] = fy.financialYear

        return kwargs

    def form_invalid(self, form):
        # Provide some extra context on the rendered view to assist with GUI behaviour.
        context = self.get_context_data(form=form)
        context["form_invalid"] = True
        return self.render_to_response(context)

    def form_valid(self, form):
        with create_revision():
            # Override a couple of form field values on save.
            new_ibmdata = form.save(commit=False)
            new_ibmdata.modifier = self.request.user

            # Uppercase the activity, project and job fields.
            new_ibmdata.activity = new_ibmdata.activity.upper()
            new_ibmdata.project = new_ibmdata.project.upper()
            new_ibmdata.job = new_ibmdata.job.upper()
            # Cast the account and service fields as string and left-pad them with zeroes.
            new_ibmdata.account = str(new_ibmdata.account).zfill(2)
            new_ibmdata.service = str(new_ibmdata.service).zfill(2)
            # Construct the ibmIdentifier field value: XXX-XX-XX-XXX-XXXX-XXX (CC-ACC-SER-ACT-PRO-JOB).
            new_ibmdata.ibmIdentifier = f"{new_ibmdata.costCentre}-{new_ibmdata.account}-{new_ibmdata.service}-{new_ibmdata.activity}-{new_ibmdata.project}-{new_ibmdata.job}"

            # Short-circuit: if a matching IBMData record exists, return to that object view instead.
            if IBMData.objects.filter(fy=new_ibmdata.fy, ibmIdentifier=new_ibmdata.ibmIdentifier).exists():
                existing_ibmdata = IBMData.objects.get(fy=new_ibmdata.fy, ibmIdentifier=new_ibmdata.ibmIdentifier)
                messages.info(self.request, f"IBM data {existing_ibmdata} already exists")
                return redirect(existing_ibmdata.get_absolute_url())

            # Set revision metadata.
            set_user(self.request.user)
            set_comment(f"{new_ibmdata} created via code update form")
            new_ibmdata.save()
            self.object = new_ibmdata

        messages.success(self.request, f"IBM data {new_ibmdata} has been created")

        # Find any matching GLPivDownload records and set the FK link.
        for glpiv in GLPivDownload.objects.filter(fy=new_ibmdata.fy, codeID=new_ibmdata.ibmIdentifier, ibmdata__isnull=True):
            glpiv.save()

        return redirect(self.object.get_absolute_url())
