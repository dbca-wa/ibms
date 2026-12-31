import csv
from collections import defaultdict
from copy import copy

from django.conf import settings
from django.contrib.contenttypes.models import ContentType
from django.db.models import Sum
from xlrd import cellname
from xlwt import Formula, XFStyle, easyxf


def service_priority_report(workbook, gl, ibm, nc_sp, pvs_sp, fm_sp):
    # Sheet 1
    sheet = workbook.get_sheet(0)

    # Download hyperlink:
    bigfont = easyxf("font: bold 1,height 360;")  # Font height is in "twips" (1/20 of a point)
    sheet.write(1, 0, Formula(f'HYPERLINK("{settings.IBM_SERVICE_PRIORITY_URI}")'), bigfont)

    # Padded zeroes number format
    pad2, pad3, pad4 = XFStyle(), XFStyle(), XFStyle()
    pad2.num_format_str = "00"
    pad3.num_format_str = "000"
    pad4.num_format_str = "0000"

    current_row = 3
    code_id = ""
    for _, data in enumerate(gl, current_row):
        # Only insert GLPivDownload objects with a matching IBMData object.
        if ibm.filter(ibmIdentifier=data.codeID):
            # We have to aggregate all the GLPivotDownload objects with
            # matching codeID values, and insert one row with total
            # ytdActual and fyBudget values.
            if code_id != data.codeID:  # Reached the next codeID value.
                code_id = data.codeID
                i = ibm.get(ibmIdentifier=data.codeID)
                current_row += 1  # Advance one row.
                sheet.write(current_row, 0, data.codeID)
                sheet.write(current_row, 1, int(data.costCentre), pad3)
                sheet.write(current_row, 2, data.account, pad2)
                sheet.write(current_row, 3, data.service, pad2)
                sheet.write(current_row, 4, data.activity)
                try:
                    sheet.write(current_row, 5, int(data.project), pad4)
                except ValueError:
                    sheet.write(current_row, 5, data.project, pad4)
                try:
                    sheet.write(current_row, 6, int(data.job), pad3)
                except ValueError:
                    sheet.write(current_row, 6, data.job, pad3)
                sheet.write(current_row, 7, data.jobName)
                sheet.write(current_row, 8, data.activityName)
                sheet.write(current_row, 9, data.projNameNo)
                sheet.write(current_row, 10, i.budgetArea)
                sheet.write(current_row, 11, i.projectSponsor)
                sheet.write(current_row, 12, i.regionalSpecificInfo)
                sheet.write(current_row, 13, i.servicePriorityID)
                sheet.write(current_row, 14, i.annualWPInfo)
                sheet.write(current_row, 15, data.mPRACategory)
                ytd = gl.filter(codeID=code_id).aggregate(Sum("ytdActual"))
                fy = gl.filter(codeID=code_id).aggregate(Sum("fybudget"))
                sheet.write(current_row, 16, ytd["ytdActual__sum"])
                sheet.write(current_row, 17, fy["fybudget__sum"])

    # Insert the footer row formulae and '#END OF INPUT'
    sheet.write(current_row + 2, 0, "#END OF INPUT")
    sheet.write(current_row + 2, 16, Formula(f"SUM({cellname(4, 16)}:{cellname(current_row, 16)})"))
    sheet.write(current_row + 2, 17, Formula(f"SUM({cellname(4, 17)}:{cellname(current_row, 17)})"))

    # Sheet 2 - Service priority checkboxes.
    sheet = workbook.get_sheet(1)
    write_service_priorities(sheet, nc_sp, pvs_sp, fm_sp)


def data_amend_report(workbook, gl, ibm, nc_sp, pvs_sp, fm_sp, ibm_filtered):
    # Sheet 1
    sheet = workbook.get_sheet(0)

    # Download hyperlink:
    bigfont = easyxf("font: bold 1,height 360;")  # Font height is in "twips" (1/20 of a point)
    sheet.write(1, 0, Formula(f'HYPERLINK("{settings.IBM_DATA_AMEND_URI}")'), bigfont)

    # Padded zeroes number format
    pad2, pad3, pad4 = XFStyle(), XFStyle(), XFStyle()
    pad2.num_format_str = "00"
    pad3.num_format_str = "000"
    pad4.num_format_str = "0000"

    current_row = 3
    code_id = ""
    for _, data in enumerate(gl, current_row):
        # Only insert GLPivDownload objects with a matching IBMData object.
        if ibm.filter(ibmIdentifier=data.codeID).exists():
            # We have to aggregate all the GLPivotDownload objects with
            # matching codeID values, and insert one row with total
            # ytdActual and fyBudget values.
            if code_id != data.codeID:  # Reached the next codeID value.
                current_row += 1  # Advance one row.
                code_id = data.codeID
                i = ibm.get(ibmIdentifier=data.codeID)
                sheet.write(current_row, 0, data.codeID)
                sheet.write(current_row, 1, int(data.costCentre), pad3)
                sheet.write(current_row, 2, data.account, pad2)
                sheet.write(current_row, 3, data.service, pad2)
                sheet.write(current_row, 4, data.activity, pad3)
                try:
                    sheet.write(current_row, 5, int(data.project), pad4)
                except ValueError:
                    sheet.write(current_row, 5, data.project, pad4)
                try:
                    sheet.write(current_row, 6, int(data.job), pad3)
                except ValueError:
                    sheet.write(current_row, 6, data.job, pad3)
                sheet.write(current_row, 7, data.jobName)
                sheet.write(current_row, 8, data.activityName)
                sheet.write(current_row, 9, data.projNameNo)
                sheet.write(current_row, 10, i.budgetArea)
                sheet.write(current_row, 11, i.projectSponsor)
                sheet.write(current_row, 14, i.regionalSpecificInfo)
                sheet.write(current_row, 15, i.servicePriorityID)
                sheet.write(current_row, 18, i.annualWPInfo)
                sheet.write(current_row, 19, data.mPRACategory)
                ytd = gl.filter(codeID=code_id).aggregate(Sum("ytdActual"))
                fy = gl.filter(codeID=code_id).aggregate(Sum("fybudget"))
                sheet.write(current_row, 20, ytd["ytdActual__sum"])
                sheet.write(current_row, 21, fy["fybudget__sum"])

    # Insert the footer row formulae and '#END OF INPUT'
    sheet.write(current_row + 2, 0, "#END OF INPUT")
    sheet.write(current_row + 2, 20, Formula(f"SUM({cellname(4, 20)}:{cellname(current_row, 20)})"))
    sheet.write(current_row + 2, 21, Formula(f"SUM({cellname(4, 21)}:{cellname(current_row, 21)})"))

    # Sheet 2 - Service priority checkboxes.
    sheet = workbook.get_sheet(1)
    write_service_priorities(sheet, nc_sp, pvs_sp, fm_sp)

    # Sheet 3: Budget area & project sponsor lookup data.
    # This is a list of unique budgetArea and projectSponsor values, written in
    # as reference data for macros.
    sheet = workbook.get_sheet(2)
    write_budget_areas(sheet, ibm_filtered)
    write_project_sponsors(sheet, ibm_filtered)
    write_regional_spec_info(sheet, ibm_filtered)

    # Select the first sheet.
    sheet = workbook.get_sheet(0)


def code_update_report(workbook_ro, workbook, gl, gl_codeids, nc_sp, pvs_sp, fm_sp, ibm):
    """This report reads from the readonly workbook in order to perform some cell processing."""
    # Sheet 1
    sheet = workbook.get_sheet(0)
    sheet_ro = workbook_ro.get_sheet(0)

    # Download hyperlink:
    bigfont = easyxf("font: bold 1,height 360;")  # Font height is in "twips" (1/20 of a point)
    url = Formula(f'HYPERLINK("{settings.IBM_CODE_UPDATER_URI}")')
    sheet.write(1, 0, url, bigfont)

    # Padded zeroes number format
    pad2, pad3, pad4 = XFStyle(), XFStyle(), XFStyle()
    pad2.num_format_str = "00"
    pad3.num_format_str = "000"
    pad4.num_format_str = "0000"

    # Find the maximum column index in the template headers (row 4).
    max_col_idx = 21  # Start at column V.
    blank_cell = False
    while not blank_cell:
        if not sheet_ro.cell_value(3, max_col_idx):  # Blank cell
            blank_cell = True
        else:
            max_col_idx += 1

    # Create a dict of the resource column headings and their column numbers by reading in
    # row 3 of the output spreadsheet.
    resource_column_indexes = {}
    resource_column_start = 21  # Column V, '0000'
    for i in range(resource_column_start, max_col_idx + 1):
        if sheet_ro.cell_value(3, i):
            resource_column_indexes[int(sheet_ro.cell_value(3, i))] = i

    # Start inserting GL codes at row 4.
    row = 4

    for _, code_id in enumerate(gl_codeids, start=1):
        # For each of the GL code IDs, take a subset of the query and insert values as required.
        gl_pivs = gl.filter(codeID=code_id)
        g = gl_pivs.first()  # Use the first GL code to write common values.

        # Fill the non-resource columns.
        sheet.write(row, 0, g.codeID)
        sheet.write(row, 1, int(g.costCentre), pad3)
        sheet.write(row, 2, g.account, pad2)
        sheet.write(row, 3, g.service, pad2)
        sheet.write(row, 4, g.activity, pad3)
        try:
            sheet.write(row, 5, int(g.project), pad4)
        except ValueError:
            sheet.write(row, 5, g.project, pad4)
        try:
            sheet.write(row, 6, int(g.job), pad3)
        except ValueError:
            sheet.write(row, 6, g.job, pad3)
        sheet.write(row, 7, g.jobName)
        sheet.write(row, 8, g.activityName)
        sheet.write(row, 9, g.projNameNo)
        sheet.write(row, 19, g.mPRACategory)

        # Write the SUM formula.
        sheet.write(row, 20, Formula(f"ROUND(SUM(V{row + 1}:GP{row + 1}), 0)"))

        # Write ytdActual values for matching resource columns (use the dict created earlier).
        # Use the column index of a matching resource code.
        # If no match found, use the '0000' column (the first).
        for gl_piv in gl_pivs:
            if gl_piv.resource in resource_column_indexes:
                sheet.write(row, resource_column_indexes[gl_piv.resource], gl_piv.ytdActual)
            else:
                sheet.write(row, resource_column_start, gl_piv.ytdActual)

        row += 1  # Advance one row, to the next Code ID.

    row += 1
    # Insert the footer row formulae and '#END OF INPUT'
    sheet.write(row, 0, "#END OF INPUT")
    sheet.write(row, 20, Formula(f"ROUND(SUM(V{row + 1}:GP{row + 1}), 0)"))
    for i in range(21, max_col_idx):
        # For cell V:<end> in the footer row, insert a SUM formula.
        sheet.write(row, i, Formula(f"ROUND(SUM({cellname(4, i)}:{cellname(row - 1, i)}), 0)"))

    # Sheet 2: Service priority checkboxes.
    sheet = workbook.get_sheet(1)
    write_service_priorities(sheet, nc_sp, pvs_sp, fm_sp)

    # Sheet 3: Budget area & project sponsor lookup data.
    # This is a list of unique budgetArea and projectSponsor values, written in
    # as reference data for macros.
    sheet = workbook.get_sheet(2)
    write_budget_areas(sheet, ibm)
    write_project_sponsors(sheet, ibm)
    write_regional_spec_info(sheet, ibm)

    # Select the first sheet.
    sheet = workbook.get_sheet(0)


def reload_report(workbook, ibm, nc_sp, pvs_sp, fm_sp, gl):
    # IBMData sheet
    sheet = workbook.get_sheet(0)
    # Define cell styles
    data_xf = easyxf("border: left thin, right thin, top thin, bottom thin;")
    pad2 = copy(data_xf)
    pad2.num_format_str = "00"
    pad3 = copy(data_xf)
    pad3.num_format_str = "000"
    pad4 = copy(data_xf)
    pad4.num_format_str = "0000"
    # Download hyperlink:
    sheet.write(1, 0, Formula(f'HYPERLINK("{settings.IBM_RELOAD_URI}")'))
    # Insert data:
    for row, data in enumerate(ibm, 3):
        sheet.write(row, 0, int(data.costCentre), pad3)
        sheet.write(row, 1, data.account, pad2)
        sheet.write(row, 2, data.service, pad2)
        sheet.write(row, 3, data.activity, pad3)
        try:
            sheet.write(row, 4, int(data.project), pad4)
        except ValueError:
            sheet.write(row, 4, data.project, pad4)
        try:
            sheet.write(row, 5, int(data.job), pad3)
        except ValueError:
            sheet.write(row, 5, data.job, pad3)
        sheet.write(row, 6, data.budgetArea, data_xf)
        sheet.write(row, 7, data.projectSponsor, data_xf)
        sheet.write(row, 8, data.regionalSpecificInfo, data_xf)
        sheet.write(row, 9, data.servicePriorityID, data_xf)
        sheet.write(row, 10, data.annualWPInfo, data_xf)
    # Make some columns wider
    sheet.col(6).width = 5000
    sheet.col(7).width = 5000
    sheet.col(8).width = 5000
    sheet.col(9).width = 5000
    sheet.col(10).width = 30000

    # Sheet 2 - Service priority checkboxes.
    sheet = workbook.get_sheet(1)
    write_service_priorities(sheet, nc_sp, pvs_sp, fm_sp)

    # Sheet 3 - GL Codes sheet
    sheet = workbook.get_sheet(2)

    for row, data in enumerate(gl):
        sheet.write(row, 0, data.gLCode)
        sheet.write(row, 1, data.shortCode)
        sheet.write(row, 2, data.shortCodeName)

    sheet.col(0).width = 7500
    sheet.col(2).width = 12500

    # Sheet 4 - Job and Job name
    sheet = workbook.get_sheet(3)

    jobs = []
    job_names = []
    job_dict = {}
    job_no_num_dict = {}
    current_row = 0
    for row, data in enumerate(gl):
        if data.job not in jobs or data.jobName not in job_names:
            # sheet.write(current_row, 0, data.job)
            # sheet.write(current_row, 1, data.jobName)
            if data.job.isdigit():
                job = {"job": int(data.job), "jobName": data.jobName}
                job_dict[current_row] = job
            else:
                job = {"job": data.job, "jobName": data.jobName}
                job_no_num_dict[current_row] = job
            jobs.append(data.job)
            job_names.append(data.jobName)
            current_row += 1
        else:
            pass
    current_row = 0
    for s in sorted(job_dict.items(), key=lambda k_v: k_v[1]["job"]):
        sheet.write(current_row, 0, str(s[1]["job"]))
        sheet.write(current_row, 1, s[1]["jobName"])
        current_row += 1

    for s in sorted(job_no_num_dict.items(), key=lambda k_v: k_v[1]["job"]):
        sheet.write(current_row, 0, s[1]["job"])
        sheet.write(current_row, 1, s[1]["jobName"])
        current_row += 1

    sheet.col(1).width = 10000
    workbook.active_sheet = 0


def write_budget_areas(sheet, ibm):
    """From a queryset of IBMData objects, write unique budgetArea values
    to the passed-in worksheet.
    """
    row = 1  # Skip the header row
    budget_areas = sorted(set(ibm.values_list("budgetArea", "costCentre")))
    for i in budget_areas:
        if i[0]:  # Non-blank only.
            sheet.write(row, 0, i[0])
            sheet.write(row, 1, i[1])
            row += 1


def write_project_sponsors(sheet, ibm):
    """From a queryset of IBMData objects, write unique projectSponsor values
    to the passed-in worksheet.
    """
    row = 1  # Skip the header row
    sponsors = sorted(set(ibm.values_list("projectSponsor", "costCentre")))
    for i in sponsors:
        if i[0]:  # Non-blank only.
            sheet.write(row, 2, i[0])
            sheet.write(row, 3, i[1])
            row += 1


def write_regional_spec_info(sheet, ibm):
    """From a queryset of IBMData objects, write unique regionalSpecificInfo values
    to the passed-in worksheet.
    """
    row = 1  # Skip the header row
    reg_info = sorted(set(ibm.values_list("regionalSpecificInfo", "costCentre")))
    for i in reg_info:
        if i[0]:  # Non-blank only.
            sheet.write(row, 4, i[0])
            sheet.write(row, 5, i[1])
            row += 1


def write_service_priorities(sheet, nc_sp, pvs_sp, fm_sp):
    """Convenience function to write Service Priorites to a passed-in sheet."""
    # Note that we can't just concat the three querysets together, because we
    # are using different models (with different field names).
    row = 0
    # NC service priorities.
    for sp in nc_sp:
        sheet.write(row, 0, sp.categoryID)
        sheet.write(row, 1, sp.servicePriorityNo)
        sheet.write(row, 2, sp.strategicPlanNo)
        sheet.write(row, 3, sp.corporateStrategyNo)
        sheet.write(row, 4, sp.assetNo)
        sheet.write(row, 5, sp.asset)
        sheet.write(row, 6, sp.targetNo)
        sheet.write(row, 7, sp.target)
        sheet.write(row, 8, sp.actionNo)
        sheet.write(row, 9, sp.action)
        sheet.write(row, 10, sp.mileNo)
        sheet.write(row, 11, sp.milestone)
        row += 1
    # PVS service priorities.
    for sp in pvs_sp:
        sheet.write(row, 0, sp.categoryID)
        sheet.write(row, 1, sp.servicePriorityNo)
        sheet.write(row, 2, sp.strategicPlanNo)
        sheet.write(row, 3, sp.corporateStrategyNo)
        sheet.write(row, 4, "")
        sheet.write(row, 5, "")
        sheet.write(row, 6, "")
        sheet.write(row, 7, "")
        sheet.write(row, 8, "")
        sheet.write(row, 9, sp.servicePriority1)
        sheet.write(row, 10, "")
        sheet.write(row, 11, sp.description)
        sheet.write(row, 12, sp.pvsExampleAnnWP)
        sheet.write(row, 13, sp.pvsExampleActNo)
        row += 1
    # FM service priorities.
    for sp in fm_sp:
        sheet.write(row, 0, sp.categoryID)
        sheet.write(row, 1, sp.servicePriorityNo)
        sheet.write(row, 2, sp.strategicPlanNo)
        sheet.write(row, 3, sp.corporateStrategyNo)
        sheet.write(row, 4, "")
        sheet.write(row, 5, "")
        sheet.write(row, 6, "")
        sheet.write(row, 7, "")
        sheet.write(row, 8, "")
        sheet.write(row, 9, sp.description)
        sheet.write(row, 10, "")
        sheet.write(row, 11, sp.description2)
        row += 1


class _Echo:
    """A pseudo-buffer that implements the write interface expected by csv.writer, returning each value rather than storing it."""

    def write(self, value):
        return value


def download_report(glpiv_qs, enhanced=False, dept_programs=False):
    """Generator that yields CSV-formatted rows for the download reports.

    Intended to be consumed by StreamingHttpResponse so that rows are sent
    to the client incrementally rather than buffering the entire CSV in memory.
    """
    writer = csv.writer(_Echo())

    # NOTE: the 'normal' and 'enhanced' download reports vary a little, with the enhanced report having two fewer columns.
    download_report_headers = [
        "IBMS ID",
        "Financial Year",
        "Download Period",
        "Cost Centre",
        "Account",
        "Service",
        "Activity",
        "Resource",
        "Project",
        "Job",
        "Short Code",
        "Short Code Name",
        "GL Code",
        "ptd Actual",
        "ptd Budget",  # Download report only
        "ytd Actual",
        "ytd Budget",
        "fy Budget",
        "ytd Variance",  # Download report only
        "cc Name",
        "Service Name",
        "Job Name",
        "Res Name No",
        "Act Name No",
        "Proj Name No",
        "Region/Branch",
        "Division",
        "Resource Category",
        "Wildfire",
        "Expense Revenue",
        "Fire Activities",
        "mPRACategory",
        "Budget Area",
        "Project Sponsor",
        "Corporate Strategy No",
        "Strategic Plan No",
        "Regional Specific Info",
        "Service Priority No",
        "Annual Works Plan",
        "Corp Strategy Description 1",
        "Corp Strategy Description 2",
        "Nat Cons Strategic Direction No",
        "Nat Cons Strat Direction Desc",
        "Nat Cons Strat Plan Aim No",
        "Nat Cons Strat Plan Aim Desc 1",
        "Nat Cons Strat Plan Aim Desc 2",
        "Nat Cons Strat Plan Action No",
        "Nat Cons Strat Plan Action Description",
        "Service Priority Description 1",
        "Service Priority Description 2",
    ]
    enhanced_report_headers = [
        "IBMS ID",
        "Financial Year",
        "Download Period",
        "Cost Centre",
        "Account",
        "Service",
        "Activity",
        "Resource",
        "Project",
        "Job",
        "Short Code",
        "Short Code Name",
        "GL Code",
        "ptd Actual",
        "ytd Actual",
        "ytd Budget",
        "fy Budget",
        "cc Name",
        "Service Name",
        "Job Name",
        "Res Name No",
        "Act Name No",
        "Proj Name No",
        "Region/Branch",
        "Division",
        "Resource Category",
        "Wildfire",
        "Expense Revenue",
        "Fire Activities",
        "mPRACategory",
        "Budget Area",
        "Project Sponsor",
        "Corporate Strategy No",
        "Strategic Plan No",
        "Regional Specific Info",
        "Service Priority No",
        "Annual Works Plan",
        "Corp Strategy Description 1",
        "Corp Strategy Description 2",
        "Nat Cons Strategic Direction No",
        "Nat Cons Strat Direction Desc",
        "Nat Cons Strat Plan Aim No",
        "Nat Cons Strat Plan Aim Desc 1",
        "Nat Cons Strat Plan Aim Desc 2",
        "Nat Cons Strat Plan Action No",
        "Nat Cons Strat Plan Action Description",
        "Service Priority Description 1",
        "Service Priority Description 2",
        "Priority Action No",
        "Priority Level",
        "Marine KPI",
        "Region Project",
        "Region Description",
    ]
    department_programs_headers = [
        "Dept Program 1",
        "Dept Program 2",
        "Dept Program 3",
    ]

    # Yield the CSV header row.
    if enhanced and dept_programs:
        yield writer.writerow(enhanced_report_headers + department_programs_headers)
    elif enhanced:
        yield writer.writerow(enhanced_report_headers)
    else:
        yield writer.writerow(download_report_headers)

    # Restrict the queryset to only the columns needed for the CSV output.
    glpiv_qs = glpiv_qs.select_related("fy", "ibmdata", "department_program").only(
        # GLPivDownload fields used in CSV rows
        "codeID",
        "fy__financialYear",
        "downloadPeriod",
        "costCentre",
        "account",
        "service",
        "activity",
        "resource",
        "project",
        "job",
        "shortCode",
        "shortCodeName",
        "gLCode",
        "ptdActual",
        "ptdBudget",
        "ytdActual",
        "ytdBudget",
        "fybudget",
        "ytdVariance",
        "ccName",
        "serviceName",
        "jobName",
        "resNameNo",
        "actNameNo",
        "projNameNo",
        "regionBranch",
        "division",
        "resourceCategory",
        "wildfire",
        "expenseRevenue",
        "fireActivities",
        "mPRACategory",
        # IBMData: GFK fields needed for service priority cache lookup
        "ibmdata__content_type_id",
        "ibmdata__object_id",
        # IBMData: data fields used in CSV rows
        "ibmdata__budgetArea",
        "ibmdata__projectSponsor",
        "ibmdata__regionalSpecificInfo",
        "ibmdata__servicePriorityID",
        "ibmdata__annualWPInfo",
        "ibmdata__priorityActionNo",
        "ibmdata__priorityLevel",
        "ibmdata__marineKPI",
        "ibmdata__regionProject",
        "ibmdata__regionDescription",
        # DepartmentProgram fields used in CSV rows
        "department_program__dept_program1",
        "department_program__dept_program2",
        "department_program__dept_program3",
    )

    # Build the service priority cache using a lightweight values_list query so that the main
    # queryset does not need to be fully evaluated into memory before row iteration begins.
    ibmdata_gfk_rows = list(
        glpiv_qs.exclude(ibmdata__isnull=True)
        .exclude(ibmdata__content_type_id__isnull=True)
        .exclude(ibmdata__object_id__isnull=True)
        .values_list("ibmdata_id", "ibmdata__content_type_id", "ibmdata__object_id")
        .distinct()
    )

    ct_to_obj_ids: dict[int, list[int]] = defaultdict(list)
    ibmdata_pk_to_gfk: dict[int, tuple[int, int]] = {}
    for ibmdata_pk, ct_id, obj_id in ibmdata_gfk_rows:
        ct_to_obj_ids[ct_id].append(obj_id)
        ibmdata_pk_to_gfk[ibmdata_pk] = (ct_id, obj_id)

    # For each content type, fetch all referenced service priority objects in one query.
    sp_cache: dict[tuple[int, int], object] = {}
    for ct_id, obj_ids in ct_to_obj_ids.items():
        try:
            model_class = ContentType.objects.get_for_id(ct_id).model_class()
            if model_class is not None:
                for sp in model_class.objects.filter(pk__in=obj_ids).select_related("corporate_strategy", "strategic_plan"):
                    sp_cache[(ct_id, sp.pk)] = sp
        except Exception:
            pass

    # Service priority cache dict keyed by ibmdata PK for lookup inside the row loop.
    ibmdata_to_sp: dict[int, object] = {}
    for ibmdata_pk, (ct_id, obj_id) in ibmdata_pk_to_gfk.items():
        sp = sp_cache.get((ct_id, obj_id))
        if sp is not None:
            ibmdata_to_sp[ibmdata_pk] = sp

    # Use iterator() to stream rows from the database in chunks rather than loading
    # all model instances into memory at once.
    for glpiv in glpiv_qs.iterator(chunk_size=500):
        # For each object, construct row content.
        department_program = glpiv.department_program
        ibmdata = glpiv.ibmdata

        if ibmdata:
            service_priority = ibmdata_to_sp.get(ibmdata.pk)
        else:
            service_priority = None

        if service_priority:
            corporate_strategy = service_priority.corporate_strategy
            strategic_plan = service_priority.strategic_plan
        else:
            corporate_strategy = None
            strategic_plan = None

        # Construct the row: either normal, enhanced, or enhanced + department programs
        if enhanced:
            row = [
                glpiv.codeID,
                glpiv.fy,
                glpiv.downloadPeriod,
                glpiv.costCentre,
                glpiv.account,
                glpiv.service,
                glpiv.activity,
                glpiv.resource,
                glpiv.project,
                glpiv.job,
                glpiv.shortCode,
                glpiv.shortCodeName,
                glpiv.gLCode,
                glpiv.ptdActual,
                glpiv.ytdActual,
                glpiv.ytdBudget,
                glpiv.fybudget,
                glpiv.ccName,
                glpiv.serviceName,
                glpiv.jobName,
                glpiv.resNameNo,
                glpiv.actNameNo,
                glpiv.projNameNo,
                glpiv.regionBranch,
                glpiv.division,
                glpiv.resourceCategory,
                glpiv.wildfire,
                glpiv.expenseRevenue,
                glpiv.fireActivities,
                glpiv.mPRACategory,
                ibmdata.budgetArea if ibmdata else "",
                ibmdata.projectSponsor if ibmdata else "",
                corporate_strategy.corporateStrategyNo if corporate_strategy else "",
                strategic_plan.strategicPlanNo if strategic_plan else "",
                ibmdata.regionalSpecificInfo if ibmdata else "",
                ibmdata.servicePriorityID if ibmdata else "",
                ibmdata.annualWPInfo if ibmdata else "",
                corporate_strategy.description1 if corporate_strategy else "",
                corporate_strategy.description2 if corporate_strategy else "",
                strategic_plan.directionNo if strategic_plan else "",
                strategic_plan.direction if strategic_plan else "",
                strategic_plan.aimNo if strategic_plan else "",
                strategic_plan.aim1 if strategic_plan else "",
                strategic_plan.aim2 if strategic_plan else "",
                strategic_plan.actionNo if strategic_plan else "",
                strategic_plan.action if strategic_plan else "",
                service_priority.get_d1() if service_priority else "",
                service_priority.get_d2() if service_priority else "",
                ibmdata.priorityActionNo if ibmdata else "",
                ibmdata.priorityLevel if ibmdata else "",
                ibmdata.marineKPI if ibmdata else "",
                ibmdata.regionProject if ibmdata else "",
                ibmdata.regionDescription if ibmdata else "",
            ]
            if dept_programs:
                row = row + [
                    department_program.dept_program1 if department_program else "",
                    department_program.dept_program2 if department_program else "",
                    department_program.dept_program3 if department_program else "",
                ]
        else:
            row = [
                glpiv.codeID,
                glpiv.fy,
                glpiv.downloadPeriod,
                glpiv.costCentre,
                glpiv.account,
                glpiv.service,
                glpiv.activity,
                glpiv.resource,
                glpiv.project,
                glpiv.job,
                glpiv.shortCode,
                glpiv.shortCodeName,
                glpiv.gLCode,
                glpiv.ptdActual,
                glpiv.ptdBudget,
                glpiv.ytdActual,
                glpiv.ytdBudget,
                glpiv.fybudget,
                glpiv.ytdVariance,
                glpiv.ccName,
                glpiv.serviceName,
                glpiv.jobName,
                glpiv.resNameNo,
                glpiv.actNameNo,
                glpiv.projNameNo,
                glpiv.regionBranch,
                glpiv.division,
                glpiv.resourceCategory,
                glpiv.wildfire,
                glpiv.expenseRevenue,
                glpiv.fireActivities,
                glpiv.mPRACategory,
                ibmdata.budgetArea if ibmdata else "",
                ibmdata.projectSponsor if ibmdata else "",
                corporate_strategy.corporateStrategyNo if corporate_strategy else "",
                strategic_plan.strategicPlanNo if strategic_plan else "",
                ibmdata.regionalSpecificInfo if ibmdata else "",
                ibmdata.servicePriorityID if ibmdata else "",
                ibmdata.annualWPInfo if ibmdata else "",
                corporate_strategy.description1 if corporate_strategy else "",
                corporate_strategy.description2 if corporate_strategy else "",
                strategic_plan.directionNo if strategic_plan else "",
                strategic_plan.direction if strategic_plan else "",
                strategic_plan.aimNo if strategic_plan else "",
                strategic_plan.aim1 if strategic_plan else "",
                strategic_plan.aim2 if strategic_plan else "",
                strategic_plan.actionNo if strategic_plan else "",
                strategic_plan.action if strategic_plan else "",
                service_priority.get_d1() if service_priority else "",
                service_priority.get_d2() if service_priority else "",
            ]

        yield writer.writerow(row)
