FROM python:3.12-slim

WORKDIR /app
COPY components/school-details/warsaw_artifacts.py components/school-details/source_artifacts.py components/school-details/piaseczno_thresholds.py components/school-details/publish_school_data.py components/school-details/schema_check.py /app/school-details/
COPY components/school-discovery/school_id.py components/school-discovery/geocode_schools.py /app/school-discovery/
COPY components/school-data-format/schemas /app/school-data-format/schemas

ENTRYPOINT ["python", "/app/school-details/publish_school_data.py"]
