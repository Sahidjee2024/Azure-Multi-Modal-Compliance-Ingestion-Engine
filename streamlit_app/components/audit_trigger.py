"""
Audit Trigger Component for the Streamlit Dashboard.

This component provides the UI for submitting new video audits:
- YouTube URL input with validation
- Compliance ruleset selector
- Optional webhook URL configuration
- Cost estimation preview
- Audit submission

Usage:
    from streamlit_app.components.audit_trigger import render_audit_trigger_page
    
    render_audit_trigger_page()
"""

import logging
from typing import Optional
from urllib.parse import urlparse

import httpx
import streamlit as st

logger = logging.getLogger(__name__)


def validate_youtube_url(url: str) -> bool:
    """
    Validate if a URL is a valid YouTube URL.
    
    Args:
        url: URL string to validate
        
    Returns:
        True if valid YouTube URL, False otherwise
    """
    try:
        parsed = urlparse(url)
        return parsed.netloc in [
            "www.youtube.com",
            "youtube.com",
            "youtu.be",
            "m.youtube.com",
        ]
    except Exception:
        return False


def extract_video_id(url: str) -> Optional[str]:
    """
    Extract video ID from a YouTube URL.
    
    Args:
        url: YouTube URL
        
    Returns:
        Video ID or None if extraction fails
    """
    try:
        parsed = urlparse(url)
        
        if parsed.netloc == "youtu.be":
            return parsed.path[1:]
        
        if parsed.netloc in ["www.youtube.com", "youtube.com", "m.youtube.com"]:
            if parsed.path == "/watch":
                return parsed.query.split("v=")[1].split("&")[0]
            elif parsed.path.startswith("/embed/"):
                return parsed.path.split("/")[2]
        
        return None
    except Exception:
        return None


async def estimate_cost(video_url: str, api_base_url: str) -> Optional[dict]:
    """
    Get cost estimate from the API.
    
    Args:
        video_url: YouTube URL to estimate
        api_base_url: FastAPI backend URL
        
    Returns:
        Cost estimate dict or None if failed
    """
    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.get(
                f"{api_base_url}/audit/estimate",
                params={"video_url": video_url},
            )
            
            if response.status_code == 200:
                return response.json()
            else:
                logger.error(f"Cost estimate failed: {response.status_code}")
                return None
    except Exception as e:
        logger.exception(f"Failed to get cost estimate: {e}")
        return None


async def submit_audit(
    video_url: str,
    ruleset: str,
    webhook_url: Optional[str],
    api_base_url: str,
) -> Optional[dict]:
    """
    Submit an audit request to the API.
    
    Args:
        video_url: YouTube URL to audit
        ruleset: Compliance ruleset name
        webhook_url: Optional webhook URL for notifications
        api_base_url: FastAPI backend URL
        
    Returns:
        Job response dict or None if failed
    """
    try:
        payload = {
            "video_url": video_url,
            "compliance_ruleset": ruleset,
        }
        
        if webhook_url:
            payload["webhook_url"] = webhook_url
        
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{api_base_url}/audit",
                json=payload,
            )
            
            if response.status_code in [200, 201]:
                return response.json()
            else:
                logger.error(f"Audit submission failed: {response.status_code}")
                return None
    except Exception as e:
        logger.exception(f"Failed to submit audit: {e}")
        return None


async def submit_batch_audit(
    video_urls: list[str],
    ruleset: str,
    webhook_url: Optional[str],
    api_base_url: str,
) -> Optional[dict]:
    """
    Submit a batch audit request to the API.
    
    Args:
        video_urls: List of YouTube URLs to audit
        ruleset: Compliance ruleset name
        webhook_url: Optional webhook URL for notifications
        api_base_url: FastAPI backend URL
        
    Returns:
        Batch job response dict or None if failed
    """
    try:
        payload = {
            "video_urls": video_urls,
            "compliance_ruleset": ruleset,
        }
        
        if webhook_url:
            payload["webhook_url"] = webhook_url
        
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
                f"{api_base_url}/audit/batch",
                json=payload,
            )
            
            if response.status_code in [200, 201]:
                return response.json()
            else:
                logger.error(f"Batch audit submission failed: {response.status_code}")
                return None
    except Exception as e:
        logger.exception(f"Failed to submit batch audit: {e}")
        return None


def render_cost_estimate_display(cost_estimate: dict) -> None:
    """
    Render the cost estimate display.
    
    Args:
        cost_estimate: Cost estimate dict from API
    """
    col1, col2, col3 = st.columns(3)
    
    with col1:
        st.metric(
            label="Estimated Cost",
            value=f"${cost_estimate.get('estimated_usd', 0):.4f}",
        )
    
    with col2:
        st.metric(
            label="Estimated Tokens",
            value=f"{cost_estimate.get('estimated_tokens', 0):,}",
        )
    
    with col3:
        st.metric(
            label="Est. Duration",
            value=f"{cost_estimate.get('estimated_duration_minutes', 0)} min",
        )
    
    # Show breakdown if available
    if "breakdown" in cost_estimate:
        with st.expander("📊 Cost Breakdown"):
            breakdown = cost_estimate["breakdown"]
            for category, cost in breakdown.items():
                st.text(f"{category.title()}: ${cost:.4f}")


def render_audit_trigger_page() -> None:
    """
    Render the audit trigger page.
    
    This is the main UI for submitting new video audits.
    """
    # Get API base URL from session state
    api_base_url = st.session_state.get("api_base_url", "http://localhost:8000")
    
    # Single audit mode (default)
    st.subheader("Single Audit")
    
    with st.form("audit_form", clear_on_submit=False):
        col1, col2 = st.columns([3, 1])
        
        with col1:
            video_url = st.text_input(
                "YouTube URL",
                placeholder="https://www.youtube.com/watch?v=...",
                help="Enter the YouTube video URL to audit",
            )
        
        with col2:
            ruleset = st.selectbox(
                "Compliance Ruleset",
                options=["default", "advertising", "financial", "privacy", "custom"],
                help="Select the compliance ruleset to apply",
            )
        
        # Optional webhook URL
        with st.expander("🔔 Advanced Options"):
            webhook_url = st.text_input(
                "Webhook URL (Optional)",
                placeholder="https://your-server.com/webhook",
                help="URL to receive audit completion notification",
            )
        
        # Form actions
        col1, col2, col3 = st.columns([2, 1, 1])
        
        with col1:
            estimate_button = st.form_submit_button(
                "💰 Estimate Cost",
                use_container_width=True,
            )
        
        with col2:
            submit_button = st.form_submit_button(
                "🚀 Start Audit",
                use_container_width=True,
                type="primary",
            )
        
        with col3:
            batch_mode_button = st.form_submit_button(
                "📦 Batch Mode",
                use_container_width=True,
            )
        
        # Handle estimate button
        if estimate_button:
            if not video_url:
                st.error("Please enter a YouTube URL")
            elif not validate_youtube_url(video_url):
                st.error("Please enter a valid YouTube URL")
            else:
                with st.spinner("Calculating cost estimate..."):
                    cost_estimate = st.session_state.get(
                        f"cost_estimate_{video_url}",
                        None,
                    )
                    
                    if cost_estimate is None:
                        cost_estimate = asyncio.run(
                            estimate_cost(video_url, api_base_url)
                        )
                    
                    if cost_estimate:
                        st.session_state[f"cost_estimate_{video_url}"] = cost_estimate
                        render_cost_estimate_display(cost_estimate)
                    else:
                        st.error("Failed to get cost estimate")
        
        # Handle submit button
        if submit_button:
            if not video_url:
                st.error("Please enter a YouTube URL")
            elif not validate_youtube_url(video_url):
                st.error("Please enter a valid YouTube URL")
            else:
                with st.spinner("Submitting audit request..."):
                    job_response = asyncio.run(
                        submit_audit(
                            video_url=video_url,
                            ruleset=ruleset,
                            webhook_url=webhook_url if webhook_url else None,
                            api_base_url=api_base_url,
                        )
                    )
                    
                    if job_response:
                        job_id = job_response.get("job_id")
                        st.success(
                            f"✅ Audit submitted successfully! Job ID: `{job_id}`"
                        )
                        
                        # Store job ID in session state
                        st.session_state.current_job_id = job_id
                        
                        # Show link to results page
                        st.info(
                            "👉 Go to **Results** page to track progress"
                        )
                    else:
                        st.error("Failed to submit audit. Is the API running?")
        
        # Handle batch mode button
        if batch_mode_button:
            st.session_state.show_batch_mode = True
    
    # Batch mode section
    if st.session_state.get("show_batch_mode", False):
        st.divider()
        st.subheader("📦 Batch Audit Mode")
        st.markdown(
            "Submit multiple videos for auditing in a single request (max 10 URLs)"
        )
        
        with st.form("batch_audit_form"):
            batch_urls_text = st.text_area(
                "YouTube URLs (one per line)",
                placeholder="https://www.youtube.com/watch?v=...\nhttps://www.youtube.com/watch?v=...",
                help="Enter up to 10 YouTube URLs, one per line",
            )
            
            batch_ruleset = st.selectbox(
                "Compliance Ruleset",
                options=["default", "advertising", "financial", "privacy", "custom"],
                key="batch_ruleset",
            )
            
            batch_webhook = st.text_input(
                "Webhook URL (Optional)",
                placeholder="https://your-server.com/webhook",
                key="batch_webhook",
            )
            
            batch_submit = st.form_submit_button(
                "🚀 Submit Batch Audit",
                type="primary",
                use_container_width=True,
            )
            
            if batch_submit:
                # Parse URLs
                video_urls = [
                    url.strip()
                    for url in batch_urls_text.split("\n")
                    if url.strip()
                ]
                
                # Validate
                if not video_urls:
                    st.error("Please enter at least one URL")
                elif len(video_urls) > 10:
                    st.error("Maximum 10 URLs allowed per batch")
                elif not all(validate_youtube_url(url) for url in video_urls):
                    st.error("Please enter valid YouTube URLs")
                else:
                    with st.spinner("Submitting batch audit request..."):
                        batch_response = asyncio.run(
                            submit_batch_audit(
                                video_urls=video_urls,
                                ruleset=batch_ruleset,
                                webhook_url=batch_webhook if batch_webhook else None,
                                api_base_url=api_base_url,
                            )
                        )
                        
                        if batch_response:
                            batch_id = batch_response.get("batch_id")
                            job_ids = batch_response.get("job_ids", [])
                            
                            st.success(
                                f"✅ Batch audit submitted! Batch ID: `{batch_id}`"
                            )
                            
                            st.info(
                                f"Created {len(job_ids)} audit jobs. "
                                f"First job ID: `{job_ids[0][:8]}...`"
                            )
                            
                            # Store first job ID for tracking
                            if job_ids:
                                st.session_state.current_job_id = job_ids[0]
                                st.session_state.current_batch_id = batch_id
                        else:
                            st.error("Failed to submit batch audit")


# Import asyncio for the component
import asyncio
