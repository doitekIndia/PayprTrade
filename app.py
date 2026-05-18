import streamlit as st
import imaplib
import email
import re
import time
import uuid
from datetime import datetime, timedelta, date
from supabase import create_client, Client

# --- SECURITY & CONFIGURATION CONFIG ---
# All credentials are safely loaded from Streamlit Secrets / GitHub Secrets
try:
    SUPABASE_URL = st.secrets["SUPABASE_URL"]
    SUPABASE_KEY = st.secrets["SUPABASE_KEY"]
    GMAIL_USER = st.secrets["GMAIL_USER"]
    GMAIL_PASS = st.secrets["GMAIL_PASS"]
    BANK_SENDER = st.secrets["BANK_SENDER"]
    ADMIN_PASSWORD = st.secrets["ADMIN_PASSWORD"]
except KeyError as e:
    st.error(f"Missing configuration secret: {e}. Please check your secrets.toml or Streamlit Cloud dashboard.")
    st.stop()

# Initialize Supabase Client
supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

st.set_page_config(page_title="TradeEdge Pro", page_icon="📈", layout="centered")

# --- UI CUSTOM STYLING ---
st.markdown("""
<style>
    .card { background: white; padding: 25px; border-radius: 15px; border: 1px solid #ddd;
            box-shadow: 0 4px 15px rgba(0,0,0,0.1); text-align: center; margin-bottom: 20px; }
    .value { font-size: 28px; font-weight: 800; color: #222; }
    .level-box { margin: 10px 0; padding: 10px; border-radius: 8px; background: #f9f9f9; }
    .green { color: #1e7e34; } .red { color: #bd2130; }
</style>
""", unsafe_allow_html=True)

# ====================== DATA RECOVERY & FUNCTIONS ======================
def get_latest_signal():
    try:
        data = supabase.table("signals").select("*").order("created_at", desc=True).limit(1).execute()
        if data.data:
            return data.data[0]
    except Exception as e:
        pass
    return {"symbol": "NO ACTIVE SIGNAL", "entry": "-", "target": "-", "stoploss": "-"}

def save_signal(symbol, entry, target, stoploss):
    try:
        supabase.table("signals").insert({
            "symbol": symbol, "entry": entry, "target": target, 
            "stoploss": stoploss, "created_at": datetime.utcnow().isoformat()
        }).execute()
        return True
    except Exception as e:
        return False

def get_all_payments():
    try:
        return supabase.table("payments").select("*").order("created_at", desc=True).execute().data
    except Exception as e:
        return []

def verify_hdfc_payment(target_utr):
    target_utr = str(target_utr).strip()
    st.info(f"🔍 Searching bank statements for UTR: **{target_utr}**")
    try:
        mail = imaplib.IMAP4_SSL("imap.gmail.com")
        mail.login(GMAIL_USER, GMAIL_PASS)
        mail.select("inbox")
        
        # Scrape past 7 days of emails to account for weekends/delays
        since_date = (date.today() - timedelta(days=7)).strftime("%d-%b-%Y")
        result, data = mail.search(None, f'(FROM "{BANK_SENDER}" SENTSINCE {since_date})')
        mail_ids = data[0].split()

        # Iterate over the last 50 emails from this sender
        for e_id in reversed(mail_ids[-50:]):
            _, msg_data = mail.fetch(e_id, "(RFC822)")
            for response_part in msg_data:
                if isinstance(response_part, tuple):
                    msg = email.message_from_bytes(response_part[1])
                    body = ""
                    if msg.is_multipart():
                        for part in msg.walk():
                            ct = part.get_content_type()
                            if ct == "text/plain":
                                body += part.get_payload(decode=True).decode(errors='ignore') + "\n"
                            elif ct == "text/html":
                                html = part.get_payload(decode=True).decode(errors='ignore')
                                html = re.sub(r'<[^>]+>', ' ', html)
                                html = re.sub(r'\s+', ' ', html)
                                body += html + "\n"
                    else:
                        body = msg.get_payload(decode=True).decode(errors='ignore')
                    
                    body = " ".join(body.split())
                    if target_utr in body:
                        st.success("✅ Payment verification successful!")
                        mail.logout()
                        return True
        mail.logout()
        return False
    except Exception as e:
        st.error(f"IMAP Mail Server Error: {e}")
        return False

@st.fragment(run_every="10s")
def active_trade_session():
    """Tracks session and logouts out after 6 hours of inactivity/access."""
    if "start_time" not in st.session_state or st.session_state.start_time is None:
        st.session_state.start_time = time.time()
        
    elapsed = int(time.time() - st.session_state.start_time)
    SESSION_DURATION = 6 * 60 * 60 # 6 Hours Session
    remaining = SESSION_DURATION - elapsed
    
    if remaining <= 0:
        st.session_state.auth = False
        st.session_state.start_time = None
        st.rerun()
        
    mins, secs = divmod(remaining, 60)
    hours, mins = divmod(mins, 60)
    st.caption(f"⏱️ Premium Session Status: Active | Auto-updates active | Expires in {hours:02d}:{mins:02d}:{secs:02d}")

# ========================= RUNTIME LOGIC =========================
if "auth" not in st.session_state:
    st.session_state.auth = False
if "admin_mode" not in st.session_state:
    st.session_state.admin_mode = False

# ------------------ SIDEBAR ADMIN LOGIN ------------------
st.sidebar.markdown("### 🔑 Dashboard Controls")
admin_pass = st.sidebar.text_input("Enter Admin Password", type="password", key="admin_input")

if st.sidebar.button("Login as Admin"):
    if admin_pass == ADMIN_PASSWORD:
        st.session_state.admin_mode = True
        st.rerun()
    else:
        st.sidebar.error("❌ Invalid Administrator Credentials")

if st.session_state.admin_mode and st.sidebar.button("Logout Admin"):
    st.session_state.admin_mode = False
    st.rerun()

# ------------------ VIEW A: ADMIN INTERFACE ------------------
if st.session_state.admin_mode:
    st.title("🛠️ Control Room Dashboard")
    tab1, tab2, tab3 = st.tabs(["📊 Publish Signals", "👥 Active Subscribers", "💰 Financial Ledger"])

    with tab1:
        st.subheader("Broadcast Premium Live Level")
        signal = get_latest_signal()
        symbol = st.text_input("Option Contract / Symbol", signal["symbol"])
        entry = st.text_input("Entry Range", signal["entry"])
        target = st.text_input("Take Profit Target(s)", signal["target"])
        stoploss = st.text_input("Stop Loss Level", signal["stoploss"])
        if st.button("Publish Signal to Webapp", type="primary"):
            if save_signal(symbol, entry, target, stoploss):
                st.success("🎯 Live levels updated globally!")
                st.rerun()

    with tab2:
        st.subheader("Registered Users Directory")
        users = get_all_payments()
        search = st.text_input("Search Registry by Phone Number")
        if search:
            users = [u for u in users if search in str(u.get("phone",""))]
        st.dataframe(users, use_container_width=True, hide_index=True)

    with tab3:
        st.subheader("Payment Logs (Supabase Sink)")
        payments = get_all_payments()
        st.dataframe(payments, use_container_width=True, hide_index=True)

# ------------------ VIEW B: CLIENT FRONTEND ------------------
else:
    if not st.session_state.auth:
        st.title("📈 TradeEdge Premium Levels Access")
        st.write("Scan the payment gateway QR below. Once completed, paste your transaction details to unlock instantly.")
        
        col1, col2 = st.columns([1, 1])
        with col1:
            try:
                st.image("qr_code.png", caption="Scan to Pay Plan Fee", use_container_width=True)
            except:
                st.warning("⚠️ QR code placeholder. Upload 'qr_code.png' to GitHub root directory.")
                
        with col2:
            phone_number = st.text_input("Phone Number (Registered ID)", placeholder="e.g. 9876543210")
            utr_num = st.text_input("12-Digit Banking UTR / Ref No.", placeholder="e.g. 580935351505")
            
            if st.button("VERIFY TRANSACTION & UNLOCK", type="primary", use_container_width=True):
                if not phone_number or not utr_num:
                    st.warning("All verification fields are required.")
                else:
                    with st.spinner("Reconciling bank records via IMAP..."):
                        # Double-spend protection lookup
                        check_db = supabase.table("payments").select("*").eq("utr", utr_num).execute()
                        if check_db.data:
                            st.error("🚫 This UTR code has already been registered.")
                        elif verify_hdfc_payment(utr_num):
                            gen_code = str(uuid.uuid4())[:8].upper()
                            supabase.table("payments").insert({
                                "phone": phone_number,
                                "utr": utr_num,
                                "code": gen_code,
                                "created_at": datetime.utcnow().isoformat()
                            }).execute()
                            
                            st.success("✅ Transaction match found!")
                            st.session_state.auth = True
                            st.session_state.start_time = time.time()
                            st.rerun()
                        else:
                            st.error("❌ No matching statement found. Please verify UTR entry or retry in 60s.")
    else:
        st.title("🚀 Active Trading Matrix")
        active_trade_session()
        
        signal = get_latest_signal()
        st.markdown(f"""
        <div class="card">
            <div class="value" style="background:#007bff; color:white; padding:10px; border-radius:8px;">{signal['symbol']}</div>
            <br>
            <div class="level-box"><div class="value">ENTRY RANGE: {signal['entry']}</div></div>
            <div class="level-box"><div class="value green">PROFIT TARGET: {signal['target']}</div></div>
            <div class="level-box"><div class="value red">SAFETY STOPLOSS: {signal['stoploss']}</div></div>
        </div>
        """, unsafe_allow_html=True)
        
        if st.button("End Premium Session (Logout)"):
            st.session_state.auth = False
            st.session_state.start_time = None
            st.rerun()
