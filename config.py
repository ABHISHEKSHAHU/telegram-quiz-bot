# ================================================================
#  CONFIGURATION FILE  —  Telegram Quiz Bot (with notifications)
# ================================================================

# --- BOT CREDENTIALS ---
TOKEN = "8464101826:AAFgFpsdmmXa8IndEpzHlEAIhGi8EUHEJS4"
GROUP_ID = -1002976320929      # Telegram Group ID
ADMIN_IDS = [7223352575]       # Admin Telegram User IDs

# --- QUIZ SETTINGS ---
QUIZ_INTERVAL_SECONDS = 30     # Time gap between two questions
QUIZ_OPEN_PERIOD = 29          # Poll open duration (seconds)

# --- SCHEDULED QUIZ TIMES ---
# Define quiz start times (24-hour format)
DAILY_QUIZ_TIMES = ["17:00", "15:00", "21:00"]

# --- QUIZ FILE MAPPING (for each time/topic) ---
QUIZ_FILES = {
    "17:00": "quiz_os.json",
    "15:00": "quiz_networking.json",
    "21:00": "quiz_dbms.json"
}

# --- QUIZ TOPICS ---
# Each time maps to a topic for pre-notification messages
QUIZ_TOPICS = {
    "17:00": "Operating System",
    "15:00": "Computer Networking",
    "21:00": "Database Management System"
}

# --- PRE-NOTIFICATION SETTINGS ---
# How long before quiz start should alert be sent
PRE_NOTIFICATION_OFFSET_MINUTES = 30    # 30 minutes before start

# --- SCORING RULES ---
POINTS_PER_CORRECT_ANSWER = 1
POINTS_PER_WRONG_ANSWER = 0

# --- LEADERBOARD SETTINGS ---
LEADERBOARD_TOP_N = 11
