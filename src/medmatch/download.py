import time

import httpx
import json


# Fetch trials from ClinicalTrials.gov
url = "https://clinicaltrials.gov/api/v2/studies"

# No "query.cond" -> every condition, not just breast cancer.
# We still keep the status filter: only trials a patient can actually enroll in.
# pageSize is maxed at 1000 so we make ~70 requests instead of ~700.
# countTotal asks the API to report how many trials match, for progress.
params = {
    "filter.overallStatus": "RECRUITING",
    "pageSize": 1000,
    "countTotal": "true",
}

all_studies = []

total_count = None    # filled in from the first response
page = 0


# Fetch all pages. ClinicalTrials.gov paginates with a nextPageToken:
# each response hands us the token for the following page until there is none.
while True:

    page += 1

    # Retry a few times with backoff so one hiccup doesn't kill a long run.
    for attempt in range(1, 6):

        try:
            response = httpx.get(url, params=params, timeout=60)
            response.raise_for_status()
            break

        except (httpx.HTTPError, httpx.TransportError) as error:

            if attempt == 5:
                raise

            wait = 2 ** attempt
            print(f"  request failed ({error!r}); retrying in {wait}s...")
            time.sleep(wait)

    data = response.json()

    if total_count is None:
        total_count = data.get("totalCount")

    studies = data.get("studies", [])

    all_studies.extend(studies)

    print(
        f"Page {page}: +{len(studies)} studies "
        f"(total so far: {len(all_studies)}"
        + (f" / {total_count}" if total_count else "")
        + ")"
    )

    next_token = data.get("nextPageToken")

    if not next_token:
        break

    params["pageToken"] = next_token

    # Be polite to the public API between pages.
    time.sleep(0.2)


print("Total studies fetched:", len(all_studies))


# Helper function to safely access nested dictionaries
def get_nested(data, *keys, default=None):

    for key in keys:

        if not isinstance(data, dict):
            return default

        data = data.get(key)

        if data is None:
            return default

    return data


# Extract information from one trial
def extract_trial(study):

    protocol = study.get("protocolSection", {})

    nct_id = get_nested(
        protocol,
        "identificationModule",
        "nctId"
    )

    trial = {
        "nct_id": nct_id,

        "title": get_nested(
            protocol,
            "identificationModule",
            "briefTitle"
        ),

        "official_title": get_nested(
            protocol,
            "identificationModule",
            "officialTitle"
        ),

        "status": get_nested(
            protocol,
            "statusModule",
            "overallStatus"
        ),

        "conditions": get_nested(
            protocol,
            "conditionsModule",
            "conditions",
            default=[]
        ),

        "brief_summary": get_nested(
            protocol,
            "descriptionModule",
            "briefSummary"
        ),

        "detailed_description": get_nested(
            protocol,
            "descriptionModule",
            "detailedDescription"
        ),

        "eligibility_criteria": get_nested(
            protocol,
            "eligibilityModule",
            "eligibilityCriteria"
        ),

        "minimum_age": get_nested(
            protocol,
            "eligibilityModule",
            "minimumAge"
        ),

        "maximum_age": get_nested(
            protocol,
            "eligibilityModule",
            "maximumAge"
        ),

        "sex": get_nested(
            protocol,
            "eligibilityModule",
            "sex"
        ),

        "healthy_volunteers": get_nested(
            protocol,
            "eligibilityModule",
            "healthyVolunteers"
        ),

        "study_type": get_nested(
            protocol,
            "designModule",
            "studyType"
        ),

        "phases": get_nested(
            protocol,
            "designModule",
            "phases",
            default=[]
        ),

        "interventions": get_nested(
            protocol,
            "armsInterventionsModule",
            "interventions",
            default=[]
        ),

        "locations": get_nested(
            protocol,
            "contactsLocationsModule",
            "locations",
            default=[]
        ),

        "sponsor": get_nested(
            protocol,
            "sponsorCollaboratorsModule",
            "leadSponsor",
            "name"
        ),

        "start_date": get_nested(
            protocol,
            "statusModule",
            "startDateStruct",
            "date"
        ),

        "primary_completion_date": get_nested(
            protocol,
            "statusModule",
            "primaryCompletionDateStruct",
            "date"
        ),

        "last_updated": get_nested(
            protocol,
            "statusModule",
            "lastUpdatePostDateStruct",
            "date"
        ),

        "url": f"https://clinicaltrials.gov/study/{nct_id}"
        if nct_id else None
    }

    return trial


# Extract all trials
trials = []

for study in all_studies:

    trial = extract_trial(study)

    trials.append(trial)


print("Total trials extracted:", len(trials))


# Save trials in a JSON file
with open("trials.json", "w") as file:

    json.dump(trials, file, indent=2)


print("Trials successfully saved to trials.json")