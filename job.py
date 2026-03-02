"""
Job announcement CRUD routes matching main.py exactly
"""

from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, EmailStr

from api.dependencies.auth import get_current_user, require_role, security
from app.services.job_announcements_service import JobAnnouncementsService

router = APIRouter(tags=["job-announcements"])


class JobAnnouncementRequest(BaseModel):
    title: str
    description: str
    requirements: Optional[str] = None
    salary_min: Optional[int] = None
    salary_max: Optional[int] = None
    salary_currency: str = "PLN"
    location: str
    job_type: str  # "full_time", "part_time", "contract", "temporary"
    vehicle_type: List[str]
    license_required: List[str]
    experience_level: str  # "entry", "intermediate", "senior", "expert"
    benefits: Optional[List[str]] = None
    contact_email: Optional[str] = None
    contact_phone: Optional[str] = None
    expires_at: Optional[str] = None
    status: Optional[str] = None  # "pending", "approved", "rejected"
    working_system: Optional[str] = None  # "2_1", "2_2", "3_1", "4_1", "6_2", "daily_return", "flexible", "other"
    marketing_option: Optional[str] = None  # Marketing option: 'basic' (49 PLN), 'standard' (99 PLN), 'urgent' (149 PLN), or None
    marketing_price: Optional[float] = 0  # Price for selected marketing option (Phase 1)


class JobApplicationRequest(BaseModel):
    cover_letter: Optional[str] = None
    right_to_work: bool = False
    years_of_experience: Optional[str] = None
    salary_expectations: Optional[str] = None
    availability_start: Optional[str] = None
    preferred_work_schedule: Optional[str] = None


class ExtendJobRequest(BaseModel):
    days: int = 30


@router.post("/job-announcements")
async def create_job_announcement(
    data: JobAnnouncementRequest, user: dict = Depends(get_current_user)
) -> Dict[str, Any]:
    """Create job announcement - matches archive/main.py behavior"""

    # Get user profile to check role (like archive/main.py)
    from app.infrastructure.supabase.client import supabase_db

    try:
        # Check profile exists and has company role
        profile_resp = supabase_db.table("profiles").select("*").eq("user_id", user["id"]).execute()
        rows = profile_resp.data or []

        if not rows:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "Profile not found",
                    "message": "You must create your profile before posting jobs",
                    "action": "Please complete your profile setup first",
                },
            )

        profile = rows[0]
        if profile.get("role") != "company":
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Company role required",
                    "message": f"Only companies can post jobs. Your current role is: {profile.get('role')}",
                    "action": "Please contact support if you need to change your role",
                },
            )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Profile check failed",
                "message": "Unable to verify your profile",
                "action": "Please try again or contact support",
            },
        )

    try:
        return JobAnnouncementsService().create_job(data.model_dump(), user["id"])
    except HTTPException:
        raise
    except Exception as e:
        import traceback
        error_details = traceback.format_exc()
        print(f"[ROUTE] ❌ Error in create_job_announcement endpoint: {e}")
        print(f"[ROUTE] Error details: {error_details}")
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Failed to create job announcement",
                "message": str(e),
                "type": type(e).__name__
            }
        )


@router.get("/job-announcements")
async def get_job_announcements(
    company_id: Optional[str] = None,
    is_active: Optional[bool] = None,
    limit: int = 50,
    offset: int = 0,
    credentials: HTTPAuthorizationCredentials = Depends(security),
) -> Dict[str, Any]:
    """Get job announcements"""
    try:
        return JobAnnouncementsService().list_jobs(company_id, is_active, limit, offset)
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get job announcements: {str(e)}")


@router.get("/job-announcements/{job_id}")
async def get_job_announcement(
    job_id: str, credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """Get specific job announcement with ownership verification (legacy compatible)"""
    try:
        from app.infrastructure.supabase.client import supabase_db

        # Get user from token
        user = supabase_db.auth.get_user(credentials.credentials).user
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")

        # Get job data
        job = JobAnnouncementsService().get_job(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Job announcement not found")

        # Get user profile to check role
        profile_resp = supabase_db.table("profiles").select("role").eq("user_id", user.id).execute()
        if not profile_resp.data:
            raise HTTPException(status_code=404, detail="Profile not found")

        role = profile_resp.data[0].get("role")

        # Admins can view any job
        if role == "admin":
            return job

        # Company can view only their own job
        if role == "company":
            company_resp = supabase_db.table("company_profiles").select("id").eq("user_id", user.id).execute()
            if not company_resp.data:
                raise HTTPException(status_code=403, detail="Company profile not found")

            company_id = company_resp.data[0]["id"]
            if job.get("company_id") != company_id:
                raise HTTPException(status_code=404, detail="Job announcement not found")

            return job

        # Other roles are not allowed
        raise HTTPException(status_code=403, detail="Access denied")

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get job announcement: {str(e)}")


@router.put("/job-announcements/{job_id}")
async def update_job_announcement(
    job_id: str, data: JobAnnouncementRequest, credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """Update job announcement"""
    try:
        update_data = data.model_dump()
        # Ownership check happens in service
        from app.infrastructure.supabase.client import supabase_db
        from app.services.job_announcements_service import JobAnnouncementsService

        user = supabase_db.auth.get_user(credentials.credentials).user
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")
        return JobAnnouncementsService().update_job(job_id, update_data, user.id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to update job announcement: {str(e)}")


@router.delete("/job-announcements/{job_id}")
async def delete_job_announcement(
    job_id: str, credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """Delete job announcement"""
    try:
        from app.infrastructure.supabase.client import supabase_db

        user = supabase_db.auth.get_user(credentials.credentials).user
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")
        return JobAnnouncementsService().delete_job(job_id, user.id)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to delete job announcement: {str(e)}")


@router.get("/job-announcements/{job_id}/best-matches")
async def get_best_driver_matches(
    job_id: str, credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """Get best matching drivers for a job announcement (legacy compatible)"""
    try:
        from app.infrastructure.supabase.client import supabase_db

        # Get user from token
        user = supabase_db.auth.get_user(credentials.credentials).user
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")

        # Get job announcement and verify ownership
        # First get the job to check company_id
        job_resp = (
            supabase_db.table("job_announcements")
            .select("id, company_id")
            .eq("id", job_id)
            .single()
            .execute()
        )

        if not job_resp.data:
            raise HTTPException(status_code=404, detail="Job announcement not found")

        job = job_resp.data
        company_id = job.get("company_id")
        
        if not company_id:
            raise HTTPException(status_code=404, detail="Job announcement not found")

        # Verify ownership by checking if company belongs to user
        company_resp = (
            supabase_db.table("company_profiles")
            .select("user_id")
            .eq("id", company_id)
            .single()
            .execute()
        )
        
        if not company_resp.data:
            raise HTTPException(status_code=404, detail="Company profile not found")
        
        company_user_id = company_resp.data.get("user_id")
        if company_user_id != user.id:
            raise HTTPException(status_code=403, detail="Access denied")
        
        # Get full job data for matching
        full_job_resp = (
            supabase_db.table("job_announcements")
            .select("*")
            .eq("id", job_id)
            .single()
            .execute()
        )
        
        if not full_job_resp.data:
            raise HTTPException(status_code=404, detail="Job announcement not found")
        
        job = full_job_resp.data

        # Get drivers looking for job
        drivers_resp = (
            supabase_db.table("driver_profiles")
            .select(
                """
            id, user_id, first_name, last_name, phone, preferred_work_mode,
            preferred_regions, preferred_vehicle_type, transport_experience,
            profile_picture_url, looking_for_job, job_description, created_at
        """
            )
            .eq("looking_for_job", True)
            .execute()
        )

        drivers = drivers_resp.data or []

        # Calculate match scores for each driver
        scored_drivers = []
        for driver in drivers:
            try:
                # Get additional driver data
                driver_id = driver["id"]

                # Get license categories
                licenses_resp = (
                    supabase_db.table("driver_license_categories")
                    .select("category")
                    .eq("driver_id", driver_id)
                    .execute()
                )
                driver["license_categories"] = [row["category"] for row in (licenses_resp.data or [])]

                # Get certifications
                certs_resp = (
                    supabase_db.table("driver_certifications")
                    .select("certification")
                    .eq("driver_id", driver_id)
                    .execute()
                )
                driver["certifications"] = [row["certification"] for row in (certs_resp.data or [])]

                # Get languages
                langs_resp = (
                    supabase_db.table("driver_languages").select("language").eq("driver_id", driver_id).execute()
                )
                driver["languages"] = [row["language"] for row in (langs_resp.data or [])]

                # Calculate match score (simplified version)
                score = 0
                reasons = []

                # Vehicle type matching
                job_vehicle_types = job.get("vehicle_type", [])
                driver_vehicle_types = driver.get("preferred_vehicle_type", [])
                if any(vt in job_vehicle_types for vt in driver_vehicle_types):
                    score += 30
                    reasons.append("Vehicle type match")

                # License matching
                job_licenses = job.get("license_required", [])
                driver_licenses = driver.get("license_categories", [])
                if any(lic in job_licenses for lic in driver_licenses):
                    score += 25
                    reasons.append("License match")

                # Experience level matching
                job_exp = job.get("experience_level", "")
                driver_exp = driver.get("transport_experience", "")
                if job_exp and driver_exp:
                    if job_exp.lower() in driver_exp.lower() or driver_exp.lower() in job_exp.lower():
                        score += 20
                        reasons.append("Experience level match")

                # Location matching (basic)
                job_location = job.get("location", "").lower()
                driver_regions = [r.lower() for r in driver.get("preferred_regions", [])]
                if any(job_location in region or region in job_location for region in driver_regions):
                    score += 15
                    reasons.append("Location preference match")

                # Work mode matching
                job_type = job.get("job_type", "")
                driver_work_mode = driver.get("preferred_work_mode", "")
                if job_type and driver_work_mode:
                    if "full" in job_type.lower() and "pełny" in driver_work_mode.lower():
                        score += 10
                        reasons.append("Work mode match")

                driver["match_score"] = score
                driver["match_reasons"] = reasons
                scored_drivers.append(driver)

            except Exception as e:
                # Skip drivers with errors but don't fail the whole request
                continue

        # Sort by match score (highest first)
        scored_drivers.sort(key=lambda x: x.get("match_score", 0), reverse=True)

        # Return top 50 matches
        return {"drivers": scored_drivers[:50]}

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to get driver matches: {str(e)}")


@router.post("/job-announcements/{job_id}/apply")
async def apply_for_job(
    job_id: str, data: JobApplicationRequest, user: dict = Depends(get_current_user)
) -> Dict[str, Any]:
    """Apply for job - matches archive/main.py behavior"""

    # Get user profile to check role (like archive/main.py)
    from app.infrastructure.supabase.client import supabase_db

    try:
        # Check profile exists and has driver role
        profile_resp = supabase_db.table("profiles").select("*").eq("user_id", user["id"]).execute()
        rows = profile_resp.data or []

        if not rows:
            raise HTTPException(
                status_code=404,
                detail={
                    "error": "Profile not found",
                    "message": "You must create your profile before applying for jobs",
                    "action": "Please complete your profile setup first",
                },
            )

        profile = rows[0]
        if profile.get("role") != "driver":
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Driver role required",
                    "message": f"Only drivers can apply for jobs. Your current role is: {profile.get('role')}",
                    "action": "Please contact support if you need to change your role",
                },
            )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Profile check failed",
                "message": "Unable to verify your profile",
                "action": "Please try again or contact support",
            },
        )

    # Check driver profile exists (like archive/main.py)
    try:
        driver_resp = supabase_db.table("driver_profiles").select("*").eq("user_id", user["id"]).execute()
        driver_rows = driver_resp.data or []

        if not driver_rows:
            raise HTTPException(
                status_code=400,
                detail={
                    "error": "Driver profile required",
                    "message": "Driver profile not found. Please complete your profile first.",
                    "action": "Please complete your driver profile setup",
                },
            )

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500,
            detail={
                "error": "Driver profile check failed",
                "message": "Unable to verify your driver profile",
                "action": "Please try again or contact support",
            },
        )

    # Apply for job
    try:
        payload = {
            "cover_letter": data.cover_letter,
            "right_to_work": data.right_to_work,
            "years_of_experience": data.years_of_experience,
            "salary_expectations": data.salary_expectations,
            "availability_start": data.availability_start,
            "preferred_work_schedule": data.preferred_work_schedule,
        }
        return JobAnnouncementsService().apply_for_job(job_id, user["id"], payload)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to apply for job: {str(e)}")


@router.post("/job-announcements/{job_id}/extend")
async def extend_job_expiration(
    job_id: str, payload: ExtendJobRequest, credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """Extend job expiration"""
    try:
        return JobAnnouncementsService().extend_job(job_id, credentials.credentials, payload.days)
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to extend job: {str(e)}")


@router.post("/job-announcements/{job_id}/reject-match")
async def reject_driver_match(
    job_id: str, driver_id: str, credentials: HTTPAuthorizationCredentials = Depends(security)
) -> Dict[str, Any]:
    """Reject a driver match for a job announcement"""
    try:
        from app.infrastructure.supabase.client import supabase_db

        # Get user from token
        user = supabase_db.auth.get_user(credentials.credentials).user
        if not user:
            raise HTTPException(status_code=401, detail="Invalid token")

        # Get job announcement and verify ownership
        job_resp = (
            supabase_db.table("job_announcements")
            .select("*, company_profiles!inner(user_id)")
            .eq("id", job_id)
            .execute()
        )

        if not job_resp.data:
            raise HTTPException(status_code=404, detail="Job announcement not found")

        job = job_resp.data[0]

        # Check ownership
        if job.get("company_profiles", {}).get("user_id") != user.id:
            raise HTTPException(status_code=403, detail="Access denied")

        # For now, just return success - the frontend will handle removing the driver from the list
        # In the future, you might want to store rejected drivers in a database table
        return {
            "success": True,
            "message": "Driver match rejected successfully",
            "job_id": job_id,
            "driver_id": driver_id,
        }

    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to reject driver match: {str(e)}")
