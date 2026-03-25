"""
Streamlit Dashboard for the Azure Multi-Modal Compliance Ingestion Engine.

This is the main entry point for the Streamlit dashboard. It provides a
user-friendly interface for:
- Submitting new video audits
- Tracking audit progress in real-time
- Viewing compliance reports and violations
- Analyzing compliance trends over time

Usage:
    uv run streamlit run streamlit_app/app.py

Pages:
    - 🎯 New Audit: Submit videos for compliance auditing
    - 📊 Results: View audit results and violation details
    - 📈 Trend Analysis: Analyze compliance scores over time
    - ⚙️ Settings: Configure dashboard settings
"""

import logging
from typing import Optional

import streamlit as st
from streamlit.runtime.scriptrunner import get_script_run_ctx

from streamlit_app.components.audit_trigger import render_audit_trigger_page
from streamlit_app.components.progress_tracker import render_progress_tracker
from streamlit_app.components.report_viewer import render_report_viewer
from streamlit_app.components.severity_breakdown import render_severity_breakdown
from streamlit_app.components.trend_view import render_trend_analysis
from streamlit_app.components.violation_timeline import render_violation_timeline

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger(__name__)

# Page configuration
st.set_page_config(
    page_title="Compliance Engine Dashboard",
    page_icon="🎯",
    layout="wide",
    initial_sidebar_state="expanded",
    menu_items={
        "Get Help": "https://github.com/compliance-engine/docs",
        "Report a bug": "https://github.com/compliance-engine/issues",
        "About": """
        **Azure Multi-Modal Compliance Ingestion Engine**
        
        Automated video compliance auditing using:
        - Azure Video Indexer for transcript/OCR extraction
        - Azure AI Search for RAG-based rule retrieval
        - GPT-4o for compliance analysis
        
        Version: 1.0.0
        """,
    },
)

# Custom CSS for better styling
st.markdown(
    """
    <style>
    /* Main container */
    .main > div {
        padding-top: 2rem;
    }
    
    /* Metric cards */
    [data-testid="stMetric"] {
        background-color: #f8f9fa;
        padding: 1rem;
        border-radius: 0.5rem;
        box-shadow: 0 2px 4px rgba(0,0,0,0.1);
    }
    
    /* Success state */
    .success-box {
        padding: 1rem;
        border-radius: 0.5rem;
        background-color: #d4edda;
        border: 1px solid #c3e6cb;
        color: #155724;
    }
    
    /* Warning state */
    .warning-box {
        padding: 1rem;
        border-radius: 0.5rem;
        background-color: #fff3cd;
        border: 1px solid #ffeaa7;
        color: #856404;
    }
    
    /* Error state */
    .error-box {
        padding: 1rem;
        border-radius: 0.5rem;
        background-color: #f8d7da;
        border: 1px solid #f5c6cb;
        color: #721c24;
    }
    
    /* Hide Streamlit branding */
    #MainMenu {visibility: hidden;}
    footer {visibility: hidden;}
    
    /* Better button styling */
    .stButton > button {
        width: 100%;
        border-radius: 0.5rem;
        font-weight: 600;
    }
    
    /* Sidebar styling */
    [data-testid="stSidebar"] {
        background-color: #f8f9fa;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def get_api_base_url() -> str:
    """Get the FastAPI backend base URL."""
    # Check if user has configured a custom URL in session state
    if "api_base_url" in st.session_state:
        return st.session_state.api_base_url
    
    # Default to localhost
    return "http://localhost:8000"


def set_api_base_url(url: str) -> None:
    """Set the FastAPI backend base URL."""
    st.session_state.api_base_url = url


def init_session_state() -> None:
    """Initialize session state variables."""
    if "current_job_id" not in st.session_state:
        st.session_state.current_job_id = None
    
    if "current_batch_id" not in st.session_state:
        st.session_state.current_batch_id = None
    
    if "api_base_url" not in st.session_state:
        st.session_state.api_base_url = "http://localhost:8000"
    
    if "last_viewed_report" not in st.session_state:
        st.session_state.last_viewed_report = None
    
    if "theme" not in st.session_state:
        st.session_state.theme = "light"


def render_header() -> None:
    """Render the application header."""
    col1, col2 = st.columns([3, 1])
    
    with col1:
        st.title("🎯 Compliance Engine Dashboard")
        st.caption("Azure Multi-Modal Compliance Ingestion Engine")
    
    with col2:
        # Status indicator
        try:
            import requests
            response = requests.get(f"{get_api_base_url()}/health", timeout=2)
            if response.status_code == 200:
                st.markdown(
                    '<div class="success-box">✓ API Connected</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div class="warning-box">⚠ API Unavailable</div>',
                    unsafe_allow_html=True,
                )
        except Exception:
            st.markdown(
                '<div class="error-box">✗ API Disconnected</div>',
                unsafe_allow_html=True,
            )


def render_sidebar() -> str:
    """
    Render the sidebar navigation.
    
    Returns:
        Selected page name
    """
    with st.sidebar:
        st.markdown("### Navigation")
        
        page = st.radio(
            "Go to",
            [
                "🎯 New Audit",
                "📊 Results",
                "📈 Trend Analysis",
                "⚙️ Settings",
            ],
            label_visibility="collapsed",
        )
        
        st.divider()
        
        # Quick stats
        st.markdown("### Quick Stats")
        
        if st.session_state.current_job_id:
            st.info(f"Active Job: `{st.session_state.current_job_id[:8]}...`")
        else:
            st.caption("No active jobs")
        
        st.divider()
        
        # Settings
        st.markdown("### API Configuration")
        api_url = st.text_input(
            "API Base URL",
            value=get_api_base_url(),
            help="FastAPI backend URL",
        )
        if api_url != get_api_base_url():
            set_api_base_url(api_url)
            st.success("API URL updated!")
        
        st.divider()
        
        # Help
        with st.expander("ℹ️ Help"):
            st.markdown("""
            **Getting Started:**
            
            1. Go to **New Audit** page
            2. Enter a YouTube URL
            3. Select compliance ruleset
            4. Click 'Estimate Cost' (optional)
            5. Click 'Start Audit'
            6. Track progress in **Results** page
            
            **Keyboard Shortcuts:**
            - `Ctrl+R`: Refresh current page
            - `Ctrl+K`: Quick navigation
            """)
        
        st.divider()
        
        # About
        st.markdown("""
        **Version:** 1.0.0
        
        Built with:
        - Streamlit
        - FastAPI
        - LangGraph
        - Azure OpenAI
        """)
    
    return page


def render_new_audit_page() -> None:
    """Render the New Audit page."""
    st.header("🎯 New Audit")
    st.markdown(
        "Submit a video for compliance auditing. The system will analyze the video "
        "content against regulatory rules and generate a detailed violation report."
    )
    
    # Check if there's an active job
    if st.session_state.current_job_id:
        st.info(
            f"Active job detected: `{st.session_state.current_job_id[:8]}...`. "
            "Go to Results page to track progress."
        )
    
    st.divider()
    
    # Render audit trigger component
    render_audit_trigger_page()


def render_results_page() -> None:
    """Render the Results page."""
    st.header("📊 Audit Results")
    st.markdown(
        "View compliance audit results, track progress, and analyze violations."
    )
    
    st.divider()
    
    # Check if we have a job ID
    if not st.session_state.current_job_id:
        st.warning(
            "No active audit job. Go to **New Audit** page to submit a video."
        )
        return
    
    # Create tabs for different views
    tab_progress, tab_report, tab_timeline, tab_severity = st.tabs(
        ["Progress", "Report", "Timeline", "Severity Breakdown"]
    )
    
    with tab_progress:
        st.subheader("Live Progress Tracking")
        render_progress_tracker(st.session_state.current_job_id)
    
    with tab_report:
        st.subheader("Compliance Report")
        render_report_viewer(st.session_state.current_job_id)
    
    with tab_timeline:
        st.subheader("Violation Timeline")
        render_violation_timeline(st.session_state.current_job_id)
    
    with tab_severity:
        st.subheader("Severity Breakdown")
        render_severity_breakdown(st.session_state.current_job_id)


def render_trend_page() -> None:
    """Render the Trend Analysis page."""
    st.header("📈 Trend Analysis")
    st.markdown(
        "Analyze compliance score trends over time for specific channels or content creators."
    )
    
    st.divider()
    
    render_trend_analysis()


def render_settings_page() -> None:
    """Render the Settings page."""
    st.header("⚙️ Settings")
    st.markdown("Configure dashboard preferences and API settings.")
    
    st.divider()
    
    # API Configuration
    st.subheader("API Configuration")
    
    api_url = st.text_input(
        "FastAPI Base URL",
        value=get_api_base_url(),
        help="The URL of the FastAPI backend server",
    )
    
    if st.button("Save API URL"):
        set_api_base_url(api_url)
        st.success(f"API URL saved: {api_url}")
    
    st.divider()
    
    # Cache Management
    st.subheader("Cache Management")
    
    col1, col2 = st.columns(2)
    
    with col1:
        if st.button("Clear Job Cache", use_container_width=True):
            st.session_state.current_job_id = None
            st.session_state.last_viewed_report = None
            st.success("Job cache cleared!")
    
    with col2:
        if st.button("Clear All Cache", use_container_width=True):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            init_session_state()
            st.success("All cache cleared!")
    
    st.divider()
    
    # About
    st.subheader("About")
    st.markdown("""
    **Azure Multi-Modal Compliance Ingestion Engine**
    
    A production-grade AI pipeline for automated video compliance auditing.
    
    **Technology Stack:**
    - **Orchestration:** LangGraph
    - **LLM:** Azure OpenAI GPT-4o
    - **Video Intelligence:** Azure Video Indexer
    - **Vector Search:** Azure AI Search
    - **Backend:** FastAPI + Celery
    - **Frontend:** Streamlit
    
    **Version:** 1.0.0
    """)


def main() -> None:
    """Main application entry point."""
    # Initialize session state
    init_session_state()
    
    # Render header
    render_header()
    
    # Render sidebar and get selected page
    selected_page = render_sidebar()
    
    # Route to appropriate page
    if selected_page == "🎯 New Audit":
        render_new_audit_page()
    elif selected_page == "📊 Results":
        render_results_page()
    elif selected_page == "📈 Trend Analysis":
        render_trend_page()
    elif selected_page == "⚙️ Settings":
        render_settings_page()


if __name__ == "__main__":
    main()
