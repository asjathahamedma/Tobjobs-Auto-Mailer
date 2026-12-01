import unittest
from datetime import date
from email import policy
from email.parser import BytesParser
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from bs4 import BeautifulSoup
from fastapi import HTTPException

from src import scraper
from src.resume_profiles import build_resume_profile
from src.web_engine import run_topjobs_search
from web_backend.app.auth import AuthenticatedUser, require_user
from web_backend.app.content import generate_application_content
from web_backend.app.schemas import ApprovedSend, SettingsUpdate
from web_backend.app import main as api_main


class WebFeatureTests(unittest.TestCase):
    def test_resume_profile_extracts_skill_keywords(self):
        profile = build_resume_profile(
            "Frontend developer with React, TypeScript, responsive design and Redux experience.",
            "frontend_resume.pdf",
        )
        self.assertIn("react", [keyword.lower() for keyword in profile["title_keywords"] + profile["description_keywords"]])
        self.assertTrue(profile["label"])
        self.assertTrue(profile["summary"])

    def test_resume_profile_extracts_a_broader_ranked_keyword_set(self):
        profile = build_resume_profile(
            "Data engineer: Python SQL PostgreSQL AWS Docker Kubernetes Airflow Spark "
            "Snowflake BigQuery ETL data modeling data warehouse Git Linux Terraform "
            "Tableau pandas numpy Excel Power BI data analysis machine learning deep learning "
            "TensorFlow PyTorch scikit learn data visualization statistics computer vision NLP "
            "Python Python",
            "data_resume.pdf",
        )
        keywords = profile["title_keywords"] + profile["description_keywords"]
        self.assertGreater(len(keywords), 22)
        self.assertIn("data engineer", profile["title_keywords"])
        self.assertIn("python", profile["description_keywords"])
        self.assertLess(profile["description_keywords"].index("python"), profile["description_keywords"].index("sql"))
        self.assertLessEqual(len(profile["title_keywords"]), 30)
        self.assertLessEqual(len(profile["description_keywords"]), 60)

    def test_profile_and_answer_bank_use_user_scoped_tables(self):
        class FakeDatabase:
            def request(self, method, table, *, params=None, body=None, **kwargs):
                self.calls = getattr(self, "calls", [])
                self.calls.append((method, table, params, body))
                if method == "GET" and table == "bot_profiles":
                    return [{"id": "profile-1", "name": "Ava", "role": "", "summary": "", "target_roles": [], "seniority_level": "mid", "years_experience": 0, "domains": [], "strengths": [], "preferred_locations": [], "remote_preference": False, "daily_apply_cap": 5, "active": True}]
                if method == "PATCH" and table == "bot_profiles":
                    return [{"id": "profile-1"}]
                if method == "POST" and table == "answer_bank":
                    return [{"id": "answer-1", **body}]
                return []

        database = FakeDatabase()
        user = AuthenticatedUser("user-1", "user@example.com", "access-token")
        profile = api_main.get_profile(user=user, db=database)
        self.assertEqual(profile["full_name"], "Ava")
        self.assertEqual(database.calls[0][2]["user_id"], "eq.user-1")
        updated = api_main.update_profile(
            payload=api_main.ProfileUpdate(full_name="Ava Lee", headline="Senior engineer", target_roles=["backend"], strengths=["Python"]),
            user=user,
            db=database,
        )
        self.assertEqual(updated["full_name"], "Ava Lee")
        self.assertEqual(database.calls[-1][1], "bot_profiles")
        self.assertEqual(database.calls[-1][3]["name"], "Ava Lee")
        answer = api_main.add_answer_bank_entry(
            payload=api_main.AnswerBankEntry(question="Why us?", answer="Because I fit the mission.", tags=["motivation"]),
            user=user,
            db=database,
        )
        self.assertIn("Why us?", answer["question"])
        self.assertEqual(database.calls[-1][3]["user_id"], "user-1")

    def test_resume_upload_fills_only_empty_candidate_profile_fields(self):
        class FakeDatabase:
            def __init__(self):
                self.calls = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                self.calls.append((method, table, params, body))
                if method == "GET" and table == "bot_profiles":
                    return [{
                        "id": "profile-1",
                        "name": "Ava Lee",
                        "role": "",
                        "summary": "My existing summary.",
                        "target_roles": [],
                        "include_keywords": [],
                        "seniority_level": "unspecified",
                        "years_experience": 0,
                        "domains": [],
                        "strengths": [],
                    }]
                return []

        database = FakeDatabase()
        fields = api_main._auto_fill_profile_from_resume(
            database,
            AuthenticatedUser("user-1", "ava@example.com", "token"),
            {
                "target_roles": ["Data Engineer"],
                "title_keywords": ["Data Engineer"],
                "include_keywords": ["Data Engineer", "python"],
                "core_skills": ["python", "sql"],
                "domains": ["data engineering"],
                "seniority_level": "senior",
                "years_experience": 5,
            },
        )

        patch_call = database.calls[-1]
        self.assertEqual(fields, ["role", "target_roles", "include_keywords", "domains", "strengths", "seniority_level", "years_experience"])
        self.assertEqual(patch_call[0:2], ("PATCH", "bot_profiles"))
        self.assertEqual(patch_call[2]["user_id"], "eq.user-1")
        self.assertNotIn("summary", patch_call[3])
        self.assertEqual(patch_call[3]["role"], "Data Engineer")

    def test_resume_upload_creates_profile_from_extracted_fields_when_missing(self):
        class FakeDatabase:
            def __init__(self):
                self.calls = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                self.calls.append((method, table, params, body))
                if method == "GET" and table == "bot_profiles":
                    return []
                return []

        database = FakeDatabase()
        fields = api_main._auto_fill_profile_from_resume(
            database,
            AuthenticatedUser("user-1", "ava@example.com", "token"),
            {
                "target_roles": ["Software Engineer"],
                "include_keywords": ["Software Engineer", "python"],
                "core_skills": ["python"],
                "domains": ["software engineering"],
                "seniority_level": "unspecified",
                "years_experience": 0,
            },
        )

        post_call = database.calls[-1]
        self.assertEqual(fields, ["role", "summary", "target_roles", "include_keywords", "domains", "strengths"])
        self.assertEqual(post_call[0:2], ("POST", "bot_profiles"))
        self.assertEqual(post_call[3]["user_id"], "user-1")
        self.assertEqual(post_call[3]["role"], "Software Engineer")
        self.assertEqual(post_call[3]["strengths"], ["python"])

    def test_education_work_and_application_events_are_user_scoped(self):
        class FakeDatabase:
            def __init__(self):
                self.calls = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                self.calls.append((method, table, params, body))
                if method == "POST" and table in {"education", "work_experience", "application_events"}:
                    return [{"id": f"{table}-1", **(body or {})}]
                if method == "GET" and table == "applications":
                    return [{"id": "application-1"}]
                if method == "GET" and table == "application_events":
                    return [{"id": "event-1", "event_type": "note", "details": "Follow up"}]
                if method == "DELETE":
                    return [{"id": params["id"].removeprefix("eq.")}]
                return []

        user = AuthenticatedUser("user-1", "user@example.com", "access-token")
        database = FakeDatabase()
        education = api_main.create_education(
            api_main.EducationEntry(school="Example University", degree="BS", start_year=2018, end_year=2022),
            user,
            database,
        )
        experience = api_main.create_work_experience(
            api_main.WorkExperienceEntry(company="Example", role="Engineer", achievements=["Delivered feature"]),
            user,
            database,
        )
        event = api_main.create_application_event(
            "application-1",
            api_main.ApplicationEventCreate(details="Follow up next week"),
            user,
            database,
        )
        events = api_main.list_application_events("application-1", user, database)

        self.assertEqual(education["school"], "Example University")
        self.assertEqual(experience["company"], "Example")
        self.assertEqual(event["details"], "Follow up next week")
        self.assertEqual(events[0]["id"], "event-1")
        for method, table, params, body in database.calls:
            if table in {"education", "work_experience", "application_events", "applications"} and params:
                self.assertEqual(params.get("user_id"), "eq.user-1")
            if method == "POST" and table in {"education", "work_experience", "application_events"}:
                self.assertEqual(body["user_id"], "user-1")

    def test_resume_variant_uses_only_selected_stored_facts_and_is_user_scoped(self):
        class FakeDatabase:
            def __init__(self):
                self.variant_body = None

            def request(self, method, table, *, params=None, body=None, **kwargs):
                if method == "GET" and table == "applications":
                    return [{"id": "application-1", "job_id": "job-1", "job_listings": {
                        "title": "Engineer", "company": "Example", "description": "Python role",
                    }}]
                if method == "GET" and table == "job_matches":
                    return [{"resume_id": "resume-1"}]
                if method == "GET" and table == "user_settings":
                    return []
                if method == "GET" and table == "resumes":
                    return [{
                        "id": "resume-1",
                        "storage_path": "user-1/resume.pdf",
                        "file_name": "resume.pdf",
                        "label": "Master resume",
                        "summary": "Engineer with Python experience.",
                        "title_keywords": ["Engineer"],
                        "description_keywords": ["Python", "SQL"],
                        "core_skills": ["Python", "SQL"],
                        "include_keywords": [],
                    }]
                if method == "GET" and table == "bot_profiles":
                    return []
                if method == "GET" and table == "work_experience":
                    return [{"id": "work-1", "company": "Example", "role": "Engineer", "achievements": ["Built API"]}]
                if method == "GET" and table == "education":
                    return [{"id": "edu-1", "school": "Example University", "degree": "BS", "field_of_study": "CS"}]
                if method == "POST" and table == "resume_variants":
                    self.variant_body = body
                    return [{"id": "variant-1", **body}]
                if method == "POST" and table == "application_events":
                    return None
                raise AssertionError(f"Unexpected database request: {method} {table}")

            def storage_request(self, method, path):
                self.storage_path = path
                return SimpleNamespace(content=b"%PDF-1.4 test resume")

        database = FakeDatabase()
        user = AuthenticatedUser("user-1", "user@example.com", "access-token")
        selection = api_main.ResumeVariantSelection(
            skill_indices=[0],
            work_experience_ids=["work-1"],
            education_ids=["edu-1"],
        )
        with (
            patch.object(api_main, "_extract_resume_text", return_value="Engineer Python"),
            patch.object(api_main, "get_settings", return_value=SimpleNamespace(groq_api_key="server-key", gemini_api_key="")),
            patch.object(api_main, "run_structured_task", return_value=selection) as ai_call,
        ):
            result = api_main.create_resume_variant("application-1", user, database)

        self.assertEqual(result["id"], "variant-1")
        self.assertEqual(database.variant_body["user_id"], "user-1")
        self.assertEqual(database.variant_body["content"]["skills"], ["Python"])
        self.assertEqual(database.variant_body["content"]["work_experience"][0]["id"], "work-1")
        self.assertEqual(database.variant_body["content"]["education"][0]["id"], "edu-1")
        self.assertEqual(ai_call.call_args.kwargs["usage_callback"] is not None, True)

    def test_resume_variant_export_escapes_untrusted_resume_text(self):
        rendered = api_main._render_resume_variant_html({
            "title": "Resume",
            "full_name": "<script>alert(1)</script>",
            "headline": "",
            "summary": "Safe <img src=x onerror=alert(1)>",
            "skills": ["<script>"],
            "work_experience": [],
            "education": [],
        })
        self.assertNotIn("<script>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertIn("&lt;img", rendered)

    def test_resume_analysis_persists_only_evidence_backed_ai_fields(self):
        class FakeDatabase:
            def request(self, method, table, *, params=None, body=None, **kwargs):
                if method == "GET" and table == "resumes":
                    return [{"id": "resume-1", "storage_path": "user-1/resume.pdf", "file_name": "resume.pdf"}]
                if method == "GET" and table == "user_settings":
                    return [{"settings": {"enable_ai_features": True}}]
                if method == "PATCH" and table == "resumes":
                    self.body = body
                    return [{"id": "resume-1", **body}]
                if method == "POST" and table == "ai_usage":
                    return None
                return []

            def storage_request(self, method, path):
                return SimpleNamespace(content=b"%PDF-1.4 test resume")

        database = FakeDatabase()
        analysis = api_main.ResumeAnalysis(
            target_roles=[{"value": "Data Engineer", "evidence": "Data Engineer"}],
            skills=[{"value": "Python", "evidence": "Python"}],
            domains=[],
            seniority={"value": "Senior", "evidence": "Senior Data Engineer"},
            years_experience=5,
            years_evidence="5 years of experience",
        )
        with (
            patch.object(api_main, "_extract_resume_text", return_value="Senior Data Engineer with Python and 5 years of experience."),
            patch.object(api_main, "get_settings", return_value=SimpleNamespace(groq_api_key="server-key", gemini_api_key="")),
            patch.object(api_main, "run_structured_task", return_value=analysis),
        ):
            result = api_main.analyze_resume(
                "resume-1",
                AuthenticatedUser("user-1", "user@example.com", "access-token"),
                database,
            )
        self.assertEqual(result["analysis_mode"], "ai_evidence_verified")
        self.assertIn("Python", database.body["core_skills"])
        self.assertEqual(database.body["years_experience"], 5)
        self.assertEqual(database.body["seniority_level"], "Senior")

    def test_resume_analysis_rejects_non_source_evidence(self):
        analysis = api_main.ResumeAnalysis(
            target_roles=[{"value": "Director", "evidence": "Director of the company"}],
        )
        with self.assertRaises(ValueError):
            api_main._validate_resume_analysis_evidence("Python developer", analysis)

    def test_resume_analysis_rejects_value_not_supported_by_cited_evidence(self):
        analysis = api_main.ResumeAnalysis(
            skills=[{"value": "Python", "evidence": "Experienced software developer"}],
        )
        with self.assertRaises(ValueError):
            api_main._validate_resume_analysis_evidence(
                "Experienced software developer",
                analysis,
            )

    def test_resume_preview_is_private_and_scoped_to_the_current_user(self):
        class FakeDatabase:
            def request(self, method, table, *, params=None, **kwargs):
                self.params = params
                return [{"storage_path": "user-1/resume.pdf", "file_name": "resume.pdf"}]

            def storage_request(self, method, path):
                self.storage_request_args = (method, path)
                return SimpleNamespace(content=b"%PDF-1.4 private resume")

        database = FakeDatabase()
        response = api_main.preview_resume(
            "resume-1",
            AuthenticatedUser("user-1", "user@example.com", "access-token"),
            database,
        )
        self.assertEqual(database.params["user_id"], "eq.user-1")
        self.assertEqual(database.storage_request_args[0], "GET")
        self.assertEqual(response.body, b"%PDF-1.4 private resume")
        self.assertEqual(response.headers["cache-control"], "private, no-store")
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.headers["content-disposition"].startswith("inline;"))

    def test_deleting_resume_unlinks_matches_preserves_history_and_selects_replacement(self):
        class FakeDatabase:
            def __init__(self):
                self.calls = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                self.calls.append((method, table, params, body))
                if method == "GET" and table == "resumes" and params.get("id") == "eq.resume-1":
                    return [{"id": "resume-1", "storage_path": "user-1/resume.pdf"}]
                if method == "GET" and table == "resumes":
                    return [{"id": "resume-2"}]
                if method == "GET" and table == "user_settings":
                    return [{"settings": {"selected_resume_id": "resume-1", "minimum_fit_score": 4}}]
                if method == "DELETE" and table == "resumes":
                    return [{"id": "resume-1"}]
                return None

            def storage_request(self, method, path):
                self.storage_call = (method, path)
                return SimpleNamespace(content=b"")

        database = FakeDatabase()
        result = api_main.delete_resume(
            "resume-1",
            AuthenticatedUser("user-1", "user@example.com", "access-token"),
            database,
        )
        self.assertEqual(result, {"ok": True, "selected_resume_id": "resume-2"})
        match_update = next(call for call in database.calls if call[1] == "job_matches")
        self.assertEqual(match_update[2]["user_id"], "eq.user-1")
        self.assertEqual(match_update[3], {"resume_id": None})
        settings_update = next(call for call in database.calls if call[0] == "POST" and call[1] == "user_settings")
        self.assertEqual(settings_update[3]["settings"], {"selected_resume_id": "resume-2", "minimum_fit_score": 4})
        self.assertFalse(any(call[1] == "applications" for call in database.calls))
        self.assertEqual(database.storage_call[0], "DELETE")
        self.assertIn("private-resumes/user-1/resume.pdf", database.storage_call[1])

    def test_resume_keyword_reextraction_updates_only_keyword_fields(self):
        existing_profile = {
            "id": "resume-1",
            "file_name": "resume.pdf",
            "label": "My edited profile",
            "summary": "My edited summary",
            "title_keywords": ["Data Engineer"],
            "description_keywords": ["Python"],
        }

        class FakeDatabase:
            def request(self, method, table, *, params=None, body=None, **kwargs):
                if method == "GET":
                    self.params = params
                    return [{"storage_path": "user-1/resume.pdf", "file_name": "resume.pdf"}]
                self.body = body
                return [existing_profile]

            def storage_request(self, method, path):
                return SimpleNamespace(content=b"%PDF-1.4 private resume")

        database = FakeDatabase()
        with patch.object(api_main, "_extract_resume_text", return_value="Data engineer with Python and AWS"):
            updated = api_main.extract_resume_keywords(
                "resume-1",
                AuthenticatedUser("user-1", "user@example.com", "access-token"),
                database,
            )
        expected = build_resume_profile("Data engineer with Python and AWS", "resume.pdf")
        self.assertEqual(database.params["user_id"], "eq.user-1")
        self.assertEqual(database.body["title_keywords"], expected["title_keywords"])
        self.assertEqual(database.body["description_keywords"], expected["description_keywords"])
        self.assertGreater(database.body["extracted_text_length"], 0)
        self.assertNotIn("label", database.body)
        self.assertNotIn("summary", database.body)
        self.assertEqual(updated["label"], "My edited profile")
        self.assertEqual(updated["summary"], "My edited summary")

    def test_settings_only_allow_topjobs_applicant_categories(self):
        settings = SettingsUpdate(category_urls=[
            "https://www.topjobs.lk/applicant/vacancybyfunctionalarea.jsp?FA=HNS&jst=OPEN",
        ])
        self.assertEqual(len(settings.category_urls), 1)
        with self.assertRaises(ValueError):
            SettingsUpdate(category_urls=["https://example.com/applicant/jobs"])
        self.assertFalse(SettingsUpdate().auto_apply_enabled)

    def test_auto_applications_require_saved_gmail_and_a_resume(self):
        user = AuthenticatedUser("user-1", "user@example.com", "access-token")

        class FakeDatabase:
            def __init__(self, *, has_credentials, has_resume):
                self.has_credentials = has_credentials
                self.has_resume = has_resume
                self.writes = []

            def request(self, method, table, **kwargs):
                if method == "GET" and table == "mailer_credentials":
                    return [{"sender_email": "user@example.com"}] if self.has_credentials else []
                if method == "GET" and table == "resumes":
                    return [{"id": "resume-1"}] if self.has_resume else []
                self.writes.append(table)
                return None

        for database, expected in [
            (FakeDatabase(has_credentials=False, has_resume=True), "Gmail App Password"),
            (FakeDatabase(has_credentials=True, has_resume=False), "resume profile"),
        ]:
            with self.assertRaises(HTTPException) as error:
                api_main.update_user_settings(SettingsUpdate(auto_apply_enabled=True), user, database)
            self.assertEqual(error.exception.status_code, 422)
            self.assertIn(expected, error.exception.detail)
            self.assertEqual(database.writes, [])

    def test_email_and_cover_letter_are_job_specific(self):
        content = generate_application_content(
            job_title="Frontend Developer",
            company="Example Ltd",
            applicant_name="Taylor Example",
            profile_summary="Frontend engineer experienced in React.",
            matched_keywords=["React", "TypeScript"],
            contact={"phone": "555-0100"},
        )
        self.assertIn("Frontend Developer", content.subject)
        self.assertIn("Example Ltd", content.cover_letter)
        self.assertIn("React", content.email)
        self.assertIn("555-0100", content.email)

    def test_unrelated_resume_summary_is_not_added_to_application_drafts(self):
        content = generate_application_content(
            job_title="Senior UI UX Engineer",
            company="Treinetic (Pvt) Ltd",
            applicant_name="Taylor Example",
            profile_summary=(
                "This profile targets data science and AI/ML roles involving Python analysis, "
                "model development, machine learning, and practical data workflows."
            ),
            matched_keywords=["UI", "UX", "React"],
            contact={},
        )
        self.assertIn("Senior UI UX Engineer", content.subject)
        self.assertIn("Treinetic (Pvt) Ltd", content.cover_letter)
        self.assertNotIn("data science", content.email)
        self.assertNotIn("data science", content.cover_letter)

    def test_sent_application_drafts_cannot_be_regenerated(self):
        class FakeDatabase:
            def __init__(self):
                self.calls = []

            def request(self, method, table, **kwargs):
                self.calls.append((method, table))
                return [{
                    "id": "application-1",
                    "job_id": "job-1",
                    "status": "applied",
                    "job_listings": {"title": "Engineer", "company": "Example Ltd"},
                }]

        database = FakeDatabase()
        with self.assertRaises(HTTPException) as error:
            api_main.generate_content(
                "application-1",
                AuthenticatedUser("user-1", "user@example.com", "access-token"),
                database,
            )
        self.assertEqual(error.exception.status_code, 409)
        self.assertEqual(database.calls, [("GET", "applications")])

    def test_running_search_can_be_cancelled_and_saved_results_are_kept(self):
        class FakeDatabase:
            def __init__(self):
                self.calls = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                self.calls.append((method, table, params, body))
                if method == "PATCH":
                    return [{"id": "run-1", "status": "cancelled", **body}]
                raise AssertionError(f"Unexpected database request: {method} {table}")

        database = FakeDatabase()
        result = api_main.cancel_search_run(
            "run-1",
            AuthenticatedUser("user-1", "user@example.com", "access-token"),
            database,
        )
        self.assertEqual(result["status"], "cancelled")
        self.assertIn("kept", result["progress"]["detail"])
        self.assertEqual(database.calls[0][2]["status"], "in.(queued,running)")

    @patch("web_backend.app.auth.requests.get")
    @patch("web_backend.app.auth.get_settings")
    def test_authentication_forwards_the_supplied_bearer_token(self, get_settings, get):
        get_settings.return_value = SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_anon_key="public-key",
        )
        get.return_value = SimpleNamespace(
            status_code=200,
            json=lambda: {"id": "user-123", "email": "user@example.com"},
        )
        user = require_user("Bearer example-session-token")
        self.assertEqual(user.id, "user-123")
        self.assertEqual(user.access_token, "example-session-token")
        self.assertEqual(
            get.call_args.kwargs["headers"]["Authorization"],
            "Bearer example-session-token",
        )

    @patch("src.web_engine.time.sleep")
    @patch.object(scraper, "analyze_job_fit")
    @patch.object(scraper, "should_run_ocr", return_value=False)
    @patch.object(scraper, "extract_ad_image_urls", return_value=[])
    @patch.object(scraper, "extract_visible_page_text", return_value="React and TypeScript")
    @patch.object(scraper, "extract_company_email", return_value="jobs@example.com")
    @patch.object(scraper, "fetch_job_page", return_value=BeautifulSoup("", "html.parser"))
    @patch.object(scraper, "load_job_listing_page")
    def test_search_persists_matching_job_through_callback(
        self,
        load_category,
        _fetch,
        _email,
        _text,
        _images,
        _ocr,
        analyze,
        _sleep,
    ):
        load_category.return_value = [{
            "url": "https://www.topjobs.lk/applicant/vacancybyfunctionalarea.jsp?rid=123",
            "title": "Frontend Developer",
            "date": date.today(),
        }]
        analyze.return_value = {
            "is_match": True,
            "profile_key": "resume-1",
            "fit_score": 8,
            "fit_feedback": "React skills matched",
            "matched_title_keywords": "Frontend",
            "matched_description_keywords": "React, TypeScript",
        }
        saved = []
        updates = []
        counts = run_topjobs_search(
            {
                "category_urls": ["https://www.topjobs.lk/applicant/jobs"],
                "recent_job_window_days": 2,
                "minimum_fit_score": 4,
                "require_remote": False,
            },
            [{"id": "resume-1", "label": "Frontend", "title_keywords": ["Frontend"], "description_keywords": ["React"]}],
            set(),
            saved.append,
            updates.append,
        )
        self.assertEqual(counts["matched"], 1)
        self.assertEqual(saved[0]["source_job_id"], "123")
        self.assertEqual(saved[0]["company_email"], "jobs@example.com")
        self.assertTrue(updates)

    def test_missing_authentication_is_rejected(self):
        with patch("web_backend.app.auth.get_settings", return_value=SimpleNamespace(
            supabase_url="https://example.supabase.co",
            supabase_anon_key="public-key",
        )):
            with self.assertRaises(HTTPException) as error:
                require_user(None)
        self.assertEqual(error.exception.status_code, 401)

    def test_approved_email_sends_resume_attachment_and_updates_status(self):
        application = {
            "id": "application-1",
            "job_id": "job-1",
            "status": "awaiting_review",
            "generated_subject": "Application",
            "generated_email": "Please review my application.",
            "job_listings": {
                "title": "Developer",
                "company_email": "jobs@example.com",
                "source_url": "https://example.com/job",
            },
        }

        class FakeDatabase:
            def request(self, method, table, *, params=None, **kwargs):
                if method == "GET" and table == "applications":
                    return [application]
                if method == "GET" and table == "job_matches":
                    return [{"resumes": {"storage_path": "user-1/resume.pdf", "file_name": "resume.pdf"}}]
                if method == "GET" and table == "mailer_credentials":
                    return [{"sender_email": "applicant@example.com", "encrypted_app_password": "encrypted"}]
                if method == "GET" and table == "user_settings":
                    return []
                if method == "PATCH" and table == "applications":
                    if params["status"] == "eq.sending":
                        return [{"id": "application-1", "status": "applied"}]
                    return [{"id": "application-1"}]
                if method == "POST" and table == "application_events":
                    return None
                raise AssertionError(f"Unexpected database request: {method} {table}")

            def storage_request(self, method, path):
                if method != "GET" or "private-resumes/user-1/resume.pdf" not in path:
                    raise AssertionError(f"Unexpected storage request: {method} {path}")
                return SimpleNamespace(content=b"%PDF-1.4 test resume")

        database = FakeDatabase()
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.sendmail.return_value = {}

        with (
            patch.object(api_main.smtplib, "SMTP_SSL", return_value=smtp) as smtp_ssl,
            patch.object(
                api_main,
                "_require_encryption",
                return_value=SimpleNamespace(decrypt=lambda _: b"gmail-app-password"),
            ),
        ):
            result = api_main.send_approved_email(
                "application-1",
                ApprovedSend(approved=True),
                AuthenticatedUser("user-1", "applicant@example.com", "access-token"),
                database,
                SimpleNamespace(state=SimpleNamespace(request_id="request-test")),
            )

        self.assertEqual(result["status"], "applied")
        smtp_ssl.assert_called_once()
        smtp.login.assert_called_once_with("applicant@example.com", "gmail-app-password")
        smtp.sendmail.assert_called_once()
        self.assertEqual(smtp.sendmail.call_args.args[0], "applicant@example.com")
        self.assertEqual(smtp.sendmail.call_args.args[1], "jobs@example.com")
        parsed_message = BytesParser(policy=policy.default).parsebytes(
            smtp.sendmail.call_args.args[2].encode()
        )
        self.assertEqual(parsed_message["Subject"], "Application")
        self.assertEqual(parsed_message.get_body(preferencelist=("plain",)).get_content().strip(), "Please review my application.")
        self.assertEqual(parsed_message.get_payload()[1].get_content_type(), "application/pdf")
        self.assertEqual(parsed_message.get_payload()[1].get_filename(), "resume.pdf")

    def test_opted_in_automatic_email_uses_same_duplicate_guard_and_marks_authorization(self):
        application = {
            "id": "application-1",
            "job_id": "job-1",
            "status": "awaiting_review",
            "generated_subject": "Application",
            "generated_email": "Please review my application.",
            "job_listings": {"title": "Developer", "company_email": "jobs@example.com"},
        }

        class FakeDatabase:
            def __init__(self):
                self.patches = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                if method == "GET" and table == "applications":
                    return [application]
                if method == "GET" and table == "job_matches":
                    return [{"resumes": {"storage_path": "user-1/resume.pdf", "file_name": "resume.pdf"}}]
                if method == "GET" and table == "mailer_credentials":
                    return [{"sender_email": "applicant@example.com", "encrypted_app_password": "encrypted"}]
                if method == "GET" and table == "user_settings":
                    return []
                if method == "PATCH" and table == "applications":
                    self.patches.append((params, body))
                    return [{"id": "application-1", "status": body["status"], **body}]
                if method == "POST" and table == "application_events":
                    return None
                raise AssertionError(f"Unexpected database request: {method} {table}")

            def storage_request(self, method, path):
                return SimpleNamespace(content=b"%PDF-1.4 test resume")

        database = FakeDatabase()
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.sendmail.return_value = {}
        with (
            patch.object(api_main.smtplib, "SMTP_SSL", return_value=smtp),
            patch.object(api_main, "_require_encryption", return_value=SimpleNamespace(
                decrypt=lambda _: b"gmail-app-password",
            )),
        ):
            result = api_main._send_application_email(
                "application-1",
                AuthenticatedUser("user-1", "applicant@example.com", "access-token"),
                database,
                request_id="search-run-1",
                automatic=True,
            )

        self.assertEqual(result["status"], "applied")
        self.assertEqual(database.patches[0][0]["status"], "eq.awaiting_review")
        self.assertIsNone(database.patches[-1][1]["approved_at"])
        self.assertIn("Automatically authorized", database.patches[-1][1]["submission_reference"])
        smtp.sendmail.assert_called_once()

    def test_sending_application_cannot_be_submitted_twice(self):
        class FakeDatabase:
            def request(self, method, table, *, params=None, **kwargs):
                if method == "GET" and table == "applications":
                    return [{
                        "id": "application-1",
                        "status": "sending",
                    }]
                raise AssertionError(f"Unexpected database request: {method} {table}")

        with patch.object(api_main.smtplib, "SMTP_SSL") as smtp_ssl:
            with self.assertRaises(HTTPException) as error:
                api_main.send_approved_email(
                    "application-1",
                    ApprovedSend(approved=True),
                    AuthenticatedUser("user-1", "applicant@example.com", "access-token"),
                    FakeDatabase(),
                    SimpleNamespace(state=SimpleNamespace(request_id="request-test")),
                )
        self.assertEqual(error.exception.status_code, 409)
        self.assertIn("Check Gmail Sent", error.exception.detail)
        smtp_ssl.assert_not_called()

    def test_gmail_authentication_failure_has_clear_error_and_marks_failed(self):
        application = {
            "id": "application-1",
            "job_id": "job-1",
            "status": "awaiting_review",
            "generated_subject": "Application",
            "generated_email": "Please review my application.",
            "job_listings": {"company_email": "jobs@example.com"},
        }

        class FakeDatabase:
            def __init__(self):
                self.status_updates = []

            def request(self, method, table, *, params=None, body=None, **kwargs):
                if method == "GET" and table == "applications":
                    return [application]
                if method == "GET" and table == "job_matches":
                    return [{"resumes": {"storage_path": "user-1/resume.pdf", "file_name": "resume.pdf"}}]
                if method == "GET" and table == "mailer_credentials":
                    return [{"sender_email": "applicant@example.com", "encrypted_app_password": "encrypted"}]
                if method == "GET" and table == "user_settings":
                    return []
                if method == "PATCH" and table == "applications":
                    self.status_updates.append(body)
                    return [{"id": "application-1"}]
                raise AssertionError(f"Unexpected database request: {method} {table}")

            def storage_request(self, method, path):
                return SimpleNamespace(content=b"%PDF-1.4 test resume")

        database = FakeDatabase()
        smtp = MagicMock()
        smtp.__enter__.return_value = smtp
        smtp.login.side_effect = api_main.smtplib.SMTPAuthenticationError(535, b"Authentication failed")
        with (
            patch.object(api_main.smtplib, "SMTP_SSL", return_value=smtp),
            patch.object(api_main, "_require_encryption", return_value=SimpleNamespace(
                decrypt=lambda _: b"gmail-app-password",
            )),
        ):
            with self.assertLogs("topjobs_web_api", level="ERROR"):
                with self.assertRaises(HTTPException) as error:
                    api_main.send_approved_email(
                        "application-1",
                        ApprovedSend(approved=True),
                        AuthenticatedUser("user-1", "applicant@example.com", "access-token"),
                        database,
                        SimpleNamespace(state=SimpleNamespace(request_id="request-test")),
                    )

        self.assertEqual(error.exception.status_code, 502)
        self.assertIn("Gmail rejected the sign-in", error.exception.detail)
        self.assertEqual(database.status_updates[-1]["status"], "failed")
        smtp.sendmail.assert_not_called()


if __name__ == "__main__":
    unittest.main()
