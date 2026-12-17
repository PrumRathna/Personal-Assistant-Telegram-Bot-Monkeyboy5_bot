
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from database.reminders import (
    create_reminder,
    get_user_reminders,
    get_reminder,
    update_reminder,
    complete_reminder,
    delete_reminder
)


# Existing test user from our previous registration test
TELEGRAM_ID = 123456789

# Create a test reminder for tomorrow
tomorrow = datetime.now(
    ZoneInfo("Asia/Phnom_Penh")
) + timedelta(days=1)

remind_at = tomorrow.replace(
    hour=9,
    minute=0,
    second=0,
    microsecond=0
).isoformat()


print("\n========== REMINDER CRUD TEST ==========\n")

# 1. CREATE
reminder_id = create_reminder(
    telegram_id=TELEGRAM_ID,
    title="Test Reminder",
    description="Testing Monkeyboy5 reminder system",
    remind_at=remind_at
)

print("1. CREATE: SUCCESS")
print("Reminder ID:", reminder_id)


# 2. READ
reminder = get_reminder(TELEGRAM_ID, reminder_id)

print("\n2. READ: SUCCESS")
print(reminder)


# 3. UPDATE
updated = update_reminder(
    telegram_id=TELEGRAM_ID,
    reminder_id=reminder_id,
    title="Updated Test Reminder",
    description="Testing update function",
    remind_at=remind_at,
    repeat_type="once"
)

print("\n3. UPDATE:", "SUCCESS" if updated else "FAILED")


# 4. COMPLETE
completed = complete_reminder(
    TELEGRAM_ID,
    reminder_id
)

print("\n4. COMPLETE:", "SUCCESS" if completed else "FAILED")


# 5. DELETE
deleted = delete_reminder(
    TELEGRAM_ID,
    reminder_id
)

print("\n5. DELETE:", "SUCCESS" if deleted else "FAILED")


print("\n========== ALL TESTS FINISHED ==========")
