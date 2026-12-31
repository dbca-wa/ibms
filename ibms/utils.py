import codecs
import csv
import io
import os
from collections.abc import Sequence
from contextlib import contextmanager
from datetime import date, datetime
from typing import Literal

from azure.storage.blob import BlobClient
from django.conf import settings
from django.contrib.auth.models import User
from reversion import create_revision, set_comment, set_user

from ibms.models import (
    CorporateStrategy,
    DepartmentProgram,
    ERServicePriority,
    FinancialYear,
    GeneralServicePriority,
    GLPivDownload,
    IBMData,
    NCServicePriority,
    NCStrategicPlan,
    PVSServicePriority,
    ServicePriorityMapping,
    SFMServicePriority,
)


class IBMSValidationError(Exception):
    """Base validation error for IBMS data import"""


class FieldLengthError(IBMSValidationError):
    """Field exceeds maximum length"""


class ColumnCountError(IBMSValidationError):
    """The number of columns for a row does not match the required count"""


def get_download_period() -> date:
    """Return the 'newest' download_period date value for all the GLPivDownload objects."""
    if not GLPivDownload.objects.exists() or not GLPivDownload.objects.filter(download_period__isnull=False).exists():
        return date.today()
    return GLPivDownload.objects.order_by("-download_period").first().download_period


def validate_char_field(field_name: str, max_length: int, data: str) -> str:
    """For a passed-in string value, validate it doesn't exceed a maximum length."""
    if len(data.strip()) > max_length:
        raise FieldLengthError(f"Record for field {field_name} exceeds maximum length of {max_length}: got {data}")
    return data.strip()


def validate_integer_field(field_name: str, data: str) -> int:
    """Validate field is an integer"""
    try:
        return int(str(data).strip())
    except (ValueError, TypeError):
        raise IBMSValidationError(f"Record for field {field_name} must be an integer, got: {data}")


def validate_column_count(row: Sequence, count: int) -> Literal[True]:
    if len(row) != count:
        raise ColumnCountError(f"Unexpected column count in row; expected {count}, received {len(row)}")
    return True


@contextmanager
def csvload_context(file_name: str):
    """For a passed-in CSV file path, returns a reader instance having context on the underlying file
    sufficient to close the file after processing via a `with` statement.
    """
    csvfile = codecs.open(file_name, encoding="utf-8", errors="ignore")
    csv.field_size_limit(settings.CSV_FILE_LIMIT)
    try:
        reader = csv.reader(csvfile, dialect="excel")
        if not csv.Sniffer().has_header(sample=csvfile.readline()):
            reader.seek(0)
        yield reader
    finally:
        csvfile.close()


@contextmanager
def blobload_context(blob_client: BlobClient):
    """For a passed-in Azure BlobClient, streams the blob content and returns a CSV reader.
    The blob is decoded as UTF-8 (ignoring errors) and wrapped in a StringIO so it can be
    iterated without writing to disk.
    """
    csv.field_size_limit(settings.CSV_FILE_LIMIT)
    stream = blob_client.download_blob()
    content = stream.readall().decode("utf-8", errors="ignore")
    csvfile = io.StringIO(content)
    try:
        reader = csv.reader(csvfile, dialect="excel")
        if not csv.Sniffer().has_header(sample=csvfile.readline()):
            csvfile.seek(0)
        yield reader
    finally:
        csvfile.close()


def ibms_import_from_csv(
    source: str | BlobClient,
    fy: FinancialYear,
    model: type[
        GLPivDownload
        | IBMData
        | CorporateStrategy
        | NCStrategicPlan
        | DepartmentProgram
        | GeneralServicePriority
        | NCServicePriority
        | PVSServicePriority
        | SFMServicePriority
        | ERServicePriority
        | ServicePriorityMapping
    ],
    user: User | None = None,
) -> tuple:
    """Generic utility function to take a CSV source (file path or Azure BlobClient),
    a FinancialYear object and an IBMS model, and import that data (update existing or create new records).
    Data validation is carried out during the import.
    """
    ctx = blobload_context(source) if isinstance(source, BlobClient) else csvload_context(source)
    return_str = None
    record_count = 0
    with ctx as reader:
        if model == GLPivDownload:
            for row in reader:
                _ = validate_column_count(row, 34)
                record_count += 1
                # NOTE: this branch differs from the others, in that it assumes a superuser will first clear existing
                # GLPivDownload records for a given financial year.
                # We can't use bulk_create here because it doesn't set the object FK links.
                try:
                    download_period = datetime.strptime(row[0], "%d/%m/%Y")
                except ValueError:
                    raise IBMSValidationError(f"Unable to parse downloadPeriod value {row[0]} as a date")
                return_str = "GL Pivot Download"
                _ = GLPivDownload.objects.create(
                    fy=fy,
                    download_period=download_period,
                    downloadPeriod=row[0],
                    costCentre=row[1],
                    account=row[2],
                    service=row[3],
                    activity=row[4],
                    resource=row[5],
                    project=row[6],
                    job=row[7],
                    shortCode=row[8],
                    shortCodeName=row[9],
                    gLCode=row[10],
                    ptdActual=row[11],
                    ptdBudget=row[12],
                    ytdActual=row[13],
                    ytdBudget=row[14],
                    fybudget=row[15],
                    ytdVariance=row[16],
                    ccName=row[17],
                    serviceName=row[18],
                    activityName=row[19],
                    resourceName=row[20],
                    projectName=row[21],
                    jobName=row[22],
                    codeID=row[23],
                    resNameNo=row[24],
                    actNameNo=row[25],
                    projNameNo=row[26],
                    regionBranch=row[27],
                    division=row[28],
                    resourceCategory=row[29],
                    wildfire=row[30],
                    expenseRevenue=row[31],
                    fireActivities=row[32],
                    mPRACategory=row[33],
                )
        elif model == IBMData:
            for row in reader:
                _ = validate_column_count(row, 17)
                record_count += 1
                return_str = "IBM Data"
                with create_revision():
                    if IBMData.objects.filter(fy=fy, ibmIdentifier=str(row[0]).upper()).exists():
                        ibmdata = IBMData.objects.get(fy=fy, ibmIdentifier=str(row[0]).upper())
                        ibmdata.costCentre = row[1]
                        ibmdata.account = row[2]
                        ibmdata.service = row[3]
                        ibmdata.activity = row[4]
                        ibmdata.project = row[5]
                        ibmdata.job = row[6]
                        ibmdata.budgetArea = row[7]
                        ibmdata.projectSponsor = row[8]
                        ibmdata.regionalSpecificInfo = row[9]
                        ibmdata.servicePriorityID = row[10]
                        ibmdata.annualWPInfo = row[11]
                        ibmdata.priorityActionNo = row[12]
                        ibmdata.priorityLevel = row[13]
                        ibmdata.marineKPI = row[14]
                        ibmdata.regionProject = row[15]
                        ibmdata.regionDescription = row[16]
                        set_comment(f"{ibmdata} amended via upload")
                        if user:
                            set_user(user)
                            ibmdata.modifier = user
                    else:
                        data = {
                            "fy": fy,
                            "ibmIdentifier": validate_char_field("ibmIdentifier", 50, row[0].upper()),
                            "costCentre": validate_char_field("costCentre", 4, row[1]),
                            "account": validate_integer_field("account", row[2]),
                            "service": validate_integer_field("service", row[3]),
                            "activity": validate_char_field("activity", 4, row[4]),
                            "project": validate_char_field("project", 6, row[5]),
                            "job": validate_char_field("job", 6, row[6]),
                            "budgetArea": validate_char_field("budgetArea", 50, row[7]),
                            "projectSponsor": validate_char_field("projectSponsor", 50, str(row[8])),
                            "regionalSpecificInfo": str(row[9]),
                            "servicePriorityID": validate_char_field("servicePriorityID", 100, row[10]),
                            "annualWPInfo": str(row[11]),
                            "priorityActionNo": str(row[12]),
                            "priorityLevel": str(row[13]),
                            "marineKPI": str(row[14]),
                            "regionProject": str(row[15]),
                            "regionDescription": str(row[16]),
                        }
                        ibmdata = IBMData(**data)
                        set_comment(f"{ibmdata} created via upload")
                        if user:
                            set_user(user)
                            ibmdata.modifier = user
                    ibmdata.save()

                    # Repeat the save, in order to try setting the service priority on the object.
                    # We can't set this before having a PK on the object, hence the conditional second save.
                    if not ibmdata.service_priority:
                        ibmdata.save()

                # Update any existing GLPivDownload objects that should now link to this object.
                for glpiv in GLPivDownload.objects.filter(fy=fy, codeID=ibmdata.ibmIdentifier, ibmdata__isnull=True):
                    glpiv.save()
        elif model == CorporateStrategy:
            for row in reader:
                _ = validate_column_count(row, 3)
                record_count += 1
                return_str = "IBMS Corporate Strategy"
                data = {
                    "fy": fy,
                    "corporateStrategyNo": validate_char_field("corporateStrategyNo", 10, row[0]),
                    "description1": str(row[1]),
                    "description2": str(row[2]),
                }
                query = {"fy": fy, "corporateStrategyNo": str(row[0])}
                _, _ = CorporateStrategy.objects.update_or_create(defaults=data, **query)
        elif model == NCStrategicPlan:
            for row in reader:
                _ = validate_column_count(row, 8)
                record_count += 1
                return_str = "Nature Conservation"
                data = {
                    "fy": fy,
                    "strategicPlanNo": validate_char_field("strategicPlanNo", 20, row[0]),
                    "directionNo": validate_char_field("directionNo", 20, row[1]),
                    "direction": str(row[2]),
                    "aimNo": validate_char_field("directionNo", 20, row[3]),
                    "aim1": str(row[4]),
                    "aim2": str(row[5]),
                    "actionNo": validate_char_field("directionNo", 20, row[6]),
                    "action": str(row[7]),
                }
                query = {"fy": fy, "strategicPlanNo": str(row[0])}
                _, _ = NCStrategicPlan.objects.update_or_create(defaults=data, **query)
        elif model == DepartmentProgram:
            for row in reader:
                _ = validate_column_count(row, 4)
                record_count += 1
                data = {
                    "fy": fy,
                    "ibmIdentifier": validate_char_field("ibmIdentifier", 100, row[0]),
                    "dept_program1": validate_char_field("DeptProgram1", 500, row[1]),
                    "dept_program2": validate_char_field("DeptProgram2", 500, row[2]),
                    "dept_program3": validate_char_field("DeptProgram3", 500, row[3]),
                }
                query = {"fy": fy, "ibmIdentifier": str(row[0])}
                department_program, _ = DepartmentProgram.objects.update_or_create(defaults=data, **query)
                # Update any GLPivDownload objects that should be linked to this object.
                for gl in GLPivDownload.objects.filter(fy=fy, codeID=department_program.ibmIdentifier, department_program__isnull=True):
                    gl.save()  # Sets the FK link on save.
        elif model == GeneralServicePriority:
            for row in reader:
                _ = validate_column_count(row, 6)
                record_count += 1
                data = {
                    "fy": fy,
                    "categoryID": validate_char_field("categoryID", 30, row[0]),
                    "servicePriorityNo": validate_char_field("servicePriorityNo", 20, row[1]),
                    "strategicPlanNo": validate_char_field("strategicPlanNo", 20, row[2]),
                    "corporateStrategyNo": row[3],
                    "description": str(row[4]),
                    "description2": str(row[5]),
                }
                query = {"fy": fy, "servicePriorityNo": str(row[1])}
                _, _ = GeneralServicePriority.objects.update_or_create(defaults=data, **query)
        elif model == NCServicePriority:
            for row in reader:
                _ = validate_column_count(row, 12)
                record_count += 1
                return_str = "Nature Conservation Service Priority"
                data = {
                    "fy": fy,
                    "categoryID": validate_char_field("categoryID", 30, row[0]),
                    "servicePriorityNo": validate_char_field("servicePriorityNo", 100, row[1]),
                    "strategicPlanNo": validate_char_field("strategicPlanNo", 100, row[2]),
                    "corporateStrategyNo": validate_char_field("corporateStrategyNo", 100, row[3]),
                    "assetNo": validate_char_field("AssetNo", 5, row[4]),
                    "asset": str(row[5]),
                    "targetNo": validate_char_field("Asset", 30, row[6]),
                    "target": str(row[7]),
                    "actionNo": str(row[8]),
                    "action": str(row[9]),
                    "mileNo": validate_char_field("MileNo", 30, row[10]),
                    "milestone": str(row[11]),
                }
                query = {"fy": fy, "servicePriorityNo": str(row[1])}
                _, _ = NCServicePriority.objects.update_or_create(defaults=data, **query)
        elif model == PVSServicePriority:
            for row in reader:
                _ = validate_column_count(row, 8)
                record_count += 1
                return_str = "Parks & Visitor Services Service Priority"
                data = {
                    "fy": fy,
                    "categoryID": validate_char_field("categoryID", 30, row[0]),
                    "servicePriorityNo": validate_char_field("servicePriorityNo", 100, row[1]),
                    "strategicPlanNo": validate_char_field("strategicPlanNo", 100, row[2]),
                    "corporateStrategyNo": row[3],
                    "servicePriority1": str(row[4]),
                    "description": str(row[5]),
                    "pvsExampleAnnWP": str(row[6]),
                    "pvsExampleActNo": str(row[7]),
                }
                query = {"fy": fy, "servicePriorityNo": str(row[1])}
                _, _ = PVSServicePriority.objects.update_or_create(defaults=data, **query)
        elif model == SFMServicePriority:
            for row in reader:
                _ = validate_column_count(row, 7)
                record_count += 1
                return_str = "Forest Management Service Priority"
                data = {
                    "fy": fy,
                    "categoryID": validate_char_field("categoryID", 30, row[0]),
                    "regionBranch": validate_char_field("regionBranch", 20, row[1]),
                    "servicePriorityNo": validate_char_field("servicePriorityNo", 20, row[2]),
                    "strategicPlanNo": validate_char_field("strategicPlanNo", 20, row[3]),
                    "corporateStrategyNo": row[4],
                    "description": str(row[5]),
                    "description2": str(row[6]),
                }
                query = {"fy": fy, "servicePriorityNo": validate_char_field("servicePriorityNo", 20, row[2])}
                _, _ = SFMServicePriority.objects.update_or_create(defaults=data, **query)
        elif model == ERServicePriority:
            for row in reader:
                _ = validate_column_count(row, 6)
                record_count += 1
                return_str = "Fire Services Service Priority"
                data = {
                    "fy": fy,
                    "categoryID": validate_char_field("categoryID", 30, row[0]),
                    "servicePriorityNo": validate_char_field("servicePriorityNo", 10, row[1]),
                    "strategicPlanNo": validate_char_field("strategicPlanNo", 10, row[2]),
                    "corporateStrategyNo": row[3],
                    "classification": str(row[4]),
                    "description": str(row[5]),
                }
                query = {"fy": fy, "servicePriorityNo": str(row[1])}
                _, _ = ERServicePriority.objects.update_or_create(defaults=data, **query)
        elif model == ServicePriorityMapping:
            for row in reader:
                _ = validate_column_count(row, 4)
                record_count += 1
                return_str = "Service Priority Mapping"
                data = {
                    "fy": fy,
                    "costCentreNo": validate_char_field("costCentreNo", 4, row[0]),
                    "wildlifeManagement": validate_char_field("wildlifeManagement", 100, row[1]),
                    "parksManagement": validate_char_field("parksManagement", 100, row[2]),
                    "forestManagement": validate_char_field("forestManagement", 100, row[3]),
                }
                _, _ = ServicePriorityMapping.objects.update_or_create(**data)

    if not return_str:
        return model._meta.verbose_name.capitalize(), record_count
    else:
        return return_str, record_count


def upload_file(source_path, container_name, conn_str, overwrite=True, blob_name=None, logger=None):
    """Upload a single file at `source_path` to Azure blob storage (`blob_name` destination name is optional)."""
    if not blob_name:
        blob_name = os.path.basename(source_path)

    blob_client = BlobClient.from_connection_string(conn_str, container_name, blob_name)

    if logger:
        logger.info(f"Uploading {source_path} to container {container_name}/{blob_name}")

    with open(file=source_path, mode="rb") as data:
        blob_client.upload_blob(data, overwrite=overwrite, validate_content=True)
