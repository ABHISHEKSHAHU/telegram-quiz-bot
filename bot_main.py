import asyncio
import json
import random
from datetime import datetime, timedelta
from telegram import Bot, Update
from telegram.ext import Application, CommandHandler, PollAnswerHandler, ContextTypes
from telegram.error import TelegramError
import config



class QuizBot:
    def __init__(self):
        self.bot = Bot(token=config.TOKEN)
        self.app = Application.builder().token(config.TOKEN).build()
        self.quiz_data = self.load_quizzes()
        self.user_scores = self.load_scores()
        self.current_quiz_index = 0
        self.active_polls = {}  # {poll_id: quiz_data}
        self.is_quiz_session_active = False
        self.quiz_session_task = None

    def load_quiz_for_time(self, quiz_time):
        """Load quiz file based on schedule time"""
        try:
            quiz_file = config.QUIZ_FILES.get(quiz_time)
            if not quiz_file:
                print(f"⚠️ No quiz file mapped for {quiz_time}")
                return []

            with open(quiz_file, 'r', encoding='utf-8') as f:
                quizzes = json.load(f)
                print(f"✅ Loaded {len(quizzes)} questions from {quiz_file}")
                return quizzes

        except FileNotFoundError:
            print(f"❌ Quiz file not found for {quiz_time}")
            return []
        except json.JSONDecodeError as e:
            print(f"❌ Error reading {quiz_file}: {e}")
            return []

    def load_quizzes(self):
        """Load quiz questions from JSON file"""
        try:
            with open('quiz_data.json', 'r', encoding='utf-8') as f:
                data = json.load(f)
                print(f"✅ Loaded {len(data)} quizzes from file")
                return data
        except FileNotFoundError:
            print("❌ quiz_data.json file not found!")
            return []
        except json.JSONDecodeError as e:
            print(f"❌ Invalid JSON format: {e}")
            return []

    def load_scores(self):
        """Load user scores from JSON file"""
        try:
            with open('user_scores.json', 'r', encoding='utf-8') as f:
                return json.load(f)
        except FileNotFoundError:
            print("ℹ️ user_scores.json not found, creating new file")
            return {}
        except json.JSONDecodeError:
            print("⚠️ Invalid user_scores.json, starting fresh")
            return {}

    def save_scores(self):
        """Save user scores to JSON file"""
        try:
            with open('user_scores.json', 'w', encoding='utf-8') as f:
                json.dump(self.user_scores, f, indent=2, ensure_ascii=False)
        except Exception as e:
            print(f"❌ Error saving scores: {e}")

    async def send_quiz(self, quiz_id=None, shuffle=False):
        """Send a quiz to the group"""
        if not self.quiz_data:
            print("❌ No quizzes available!")
            return None

        # Select quiz
        if quiz_id is not None:
            quiz = next((q for q in self.quiz_data if q['id'] == quiz_id), None)
            if not quiz:
                print(f"❌ Quiz with ID {quiz_id} not found")
                return None
        else:
            quiz = self.quiz_data[self.current_quiz_index]
            self.current_quiz_index = (self.current_quiz_index + 1) % len(self.quiz_data)

        try:
            # Shuffle options if requested
            options = quiz['options'].copy()
            correct_answer = options[quiz['correct_option_id']]

            if shuffle:
                random.shuffle(options)
                new_correct_id = options.index(correct_answer)
            else:
                new_correct_id = quiz['correct_option_id']

            # Send poll
            message = await self.bot.send_poll(
                chat_id=config.GROUP_ID,
                question=f"❓ {quiz['question']}",
                options=options,
                type="quiz",
                correct_option_id=new_correct_id,
                explanation=quiz.get('explanation', ''),
                open_period=config.QUIZ_OPEN_PERIOD,
                is_anonymous=False  # Non-anonymous so we can track answers
            )

            # Store poll data for tracking
            self.active_polls[message.poll.id] = {
                'quiz_id': quiz['id'],
                'correct_option_id': new_correct_id,
                'category': quiz.get('category', 'general'),
                'difficulty': quiz.get('difficulty', 'medium')
            }

            timestamp = datetime.now().strftime("%H:%M:%S")
            print(f"✅ [{timestamp}] Quiz #{quiz['id']} sent: {quiz['question'][:50]}...")

            return message

        except TelegramError as e:
            print(f"❌ Telegram error sending quiz: {e}")
            return None
        except Exception as e:
            print(f"❌ Unexpected error sending quiz: {e}")
            return None

    async def handle_poll_answer(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle quiz answer and update scores"""
        answer = update.poll_answer
        user = answer.user
        user_id = str(user.id)
        poll_id = answer.poll_id

        # Check if this poll is being tracked
        if poll_id not in self.active_polls:
            return

        poll_data = self.active_polls[poll_id]

        # Initialize user score if new user
        if user_id not in self.user_scores:
            self.user_scores[user_id] = {
                "user_id": user.id,
                "name": user.first_name,
                "username": user.username or "N/A",
                "total_quizzes": 0,
                "correct_answers": 0,
                "wrong_answers": 0,
                "score": 0,
                "accuracy": 0.0,
                "last_active": datetime.now().isoformat()
            }

        # Get selected answer
        selected_option = answer.option_ids[0] if answer.option_ids else None

        if selected_option is None:
            return

        # Check if answer is correct
        is_correct = selected_option == poll_data['correct_option_id']

        # Update user statistics
        user_data = self.user_scores[user_id]
        user_data["total_quizzes"] += 1
        user_data["last_active"] = datetime.now().isoformat()

        if is_correct:
            user_data["correct_answers"] += 1
            user_data["score"] += config.POINTS_PER_CORRECT_ANSWER
            result_emoji = "✅"
            result_text = "Correct"
        else:
            user_data["wrong_answers"] += 1
            user_data["score"] += config.POINTS_PER_WRONG_ANSWER
            result_emoji = "❌"
            result_text = "Wrong"

        # Calculate accuracy
        user_data["accuracy"] = round(
            (user_data["correct_answers"] / user_data["total_quizzes"]) * 100, 2
        )

        # Save scores
        self.save_scores()

        # Log the answer
        timestamp = datetime.now().strftime("%H:%M:%S")
        username_display = f"@{user.username}" if user.username else user_id
        print(f"   [{timestamp}] {result_emoji} {user.first_name} ({username_display}): {result_text}")

    async def start_quiz_session(self, num_quizzes=None, shuffle=False):
        """Start a continuous quiz session with intervals"""
        if self.is_quiz_session_active:
            print("⚠️ Quiz session already active!")
            return

        self.is_quiz_session_active = True
        quiz_count = num_quizzes or len(self.quiz_data)

        print(f"\n🎮 Starting quiz session: {quiz_count} quizzes")
        print(f"⏱️ Interval: {config.QUIZ_INTERVAL_SECONDS} seconds\n")

        try:
            for i in range(quiz_count):
                if not self.is_quiz_session_active:
                    print("⏹️ Quiz session stopped")
                    break

                # Send quiz
                await self.send_quiz(shuffle=shuffle)

                # Wait before next quiz (except for last quiz)
                if i < quiz_count - 1:
                    print(f"⏳ Waiting {config.QUIZ_INTERVAL_SECONDS} seconds for next quiz...\n")
                    await asyncio.sleep(config.QUIZ_INTERVAL_SECONDS)

            print(f"✅ Quiz session completed! ({quiz_count} quizzes sent)\n")

        except Exception as e:
            print(f"❌ Error in quiz session: {e}")
        finally:
            self.is_quiz_session_active = False

    async def stop_quiz_session(self):
        """Stop the current quiz session"""
        if not self.is_quiz_session_active:
            return False

        self.is_quiz_session_active = False
        print("🛑 Stopping quiz session...")
        return True

    # ============ COMMAND HANDLERS ============

    async def cmd_start(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /start command"""
        welcome_text = """
🤖 **Welcome to Quiz Bot!** 🎯

📚 **Available Commands:**

**For Everyone:**
/mystats - Apne quiz stats dekho
/leaderboard - Top performers dekho
/help - Ye help message dekho

**For Admins:**
/quiz - Single quiz bhejo
/startquiz [number] - Multiple quizzes session start karo
/stopquiz - Quiz session stop karo
/stats - Overall bot statistics

⏰ **Automatic Daily Quizzes:**
Quizzes automatically send hoti hain at:
""" + "\n".join([f"• {time}" for time in config.DAILY_QUIZ_TIMES]) + f"""

⚡ **Quiz Interval:** {config.QUIZ_INTERVAL_SECONDS} seconds between quizzes

🏆 **Scoring:**
✅ Correct Answer = +{config.POINTS_PER_CORRECT_ANSWER} points
❌ Wrong Answer = {config.POINTS_PER_WRONG_ANSWER} points

Good luck! 🍀
        """
        await update.message.reply_text(welcome_text, parse_mode='Markdown')

    async def cmd_help(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /help command"""
        await self.cmd_start(update, context)

    async def cmd_quiz(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /quiz command - Send single quiz (Admin only)"""
        user_id = update.effective_user.id

        if user_id not in config.ADMIN_IDS:
            await update.message.reply_text("❌ Only admins can use this command!")
            return

        result = await self.send_quiz()

        if result:
            await update.message.reply_text("✅ Quiz sent successfully!")
        else:
            await update.message.reply_text("❌ Failed to send quiz!")

    async def cmd_startquiz(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /startquiz command - Start quiz session (Admin only)"""
        user_id = update.effective_user.id

        if user_id not in config.ADMIN_IDS:
            await update.message.reply_text("❌ Only admins can use this command!")
            return

        if self.is_quiz_session_active:
            await update.message.reply_text("⚠️ Quiz session already running!")
            return

        # Get number of quizzes from command args
        num_quizzes = None
        if context.args:
            try:
                num_quizzes = int(context.args[0])
                if num_quizzes <= 0 or num_quizzes > len(self.quiz_data):
                    await update.message.reply_text(
                        f"❌ Please enter a number between 1 and {len(self.quiz_data)}"
                    )
                    return
            except ValueError:
                await update.message.reply_text("❌ Invalid number format!")
                return
        else:
            num_quizzes = len(self.quiz_data)

        await update.message.reply_text(
            f"🎮 Starting quiz session with {num_quizzes} quizzes!\n"
            f"⏱️ {config.QUIZ_INTERVAL_SECONDS} seconds interval between quizzes"
        )

        # Start quiz session in background
        self.quiz_session_task = asyncio.create_task(
            self.start_quiz_session(num_quizzes=num_quizzes, shuffle=True)
        )

    async def cmd_stopquiz(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /stopquiz command - Stop quiz session (Admin only)"""
        user_id = update.effective_user.id

        if user_id not in config.ADMIN_IDS:
            await update.message.reply_text("❌ Only admins can use this command!")
            return

        stopped = await self.stop_quiz_session()

        if stopped:
            await update.message.reply_text("🛑 Quiz session stopped!")
        else:
            await update.message.reply_text("ℹ️ No active quiz session to stop")

    async def cmd_leaderboard(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /leaderboard command - Show top players"""
        if not self.user_scores:
            await update.message.reply_text("📊 No scores yet! Start playing quizzes!")
            return

        # Sort users by score
        sorted_users = sorted(
            self.user_scores.items(),
            key=lambda x: (x[1]['score'], x[1]['accuracy']),
            reverse=True
        )

        # Build leaderboard message
        leaderboard_text = "🏆 **LEADERBOARD** 🏆\n"
        leaderboard_text += f"Top {min(config.LEADERBOARD_TOP_N, len(sorted_users))} Players\n\n"

        medals = ["🥇", "🥈", "🥉"]

        for idx, (user_id, data) in enumerate(sorted_users[:config.LEADERBOARD_TOP_N], 1):
            medal = medals[idx - 1] if idx <= 3 else f"{idx}."
            username = f"@{data['username']}" if data['username'] != "N/A" else "No username"

            leaderboard_text += f"{medal} **{data['name']}** ({username})\n"
            leaderboard_text += f"   💯 Score: **{data['score']}** | "
            leaderboard_text += f"📊 Accuracy: **{data['accuracy']}%**\n"
            leaderboard_text += f"   ✅ {data['correct_answers']} | "
            leaderboard_text += f"❌ {data['wrong_answers']} | "
            leaderboard_text += f"📝 Total: {data['total_quizzes']}\n\n"

        await update.message.reply_text(leaderboard_text, parse_mode='Markdown')

    async def cmd_mystats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /mystats command - Show personal statistics"""
        user_id = str(update.effective_user.id)

        if user_id not in self.user_scores:
            await update.message.reply_text(
                "📊 You haven't attempted any quizzes yet!\n"
                "Start playing to see your stats! 🎯"
            )
            return

        data = self.user_scores[user_id]

        # Calculate rank
        sorted_users = sorted(
            self.user_scores.items(),
            key=lambda x: (x[1]['score'], x[1]['accuracy']),
            reverse=True
        )
        rank = next((i for i, (uid, _) in enumerate(sorted_users, 1) if uid == user_id), 0)

        stats_text = f"""
📊 **YOUR STATISTICS** 📊

👤 **Player:** {data['name']}
🏅 **Rank:** #{rank} out of {len(self.user_scores)}

💯 **Score:** {data['score']} points
📊 **Accuracy:** {data['accuracy']}%

📝 **Total Quizzes:** {data['total_quizzes']}
✅ **Correct:** {data['correct_answers']}
❌ **Wrong:** {data['wrong_answers']}

Keep playing to improve! 🚀
        """

        await update.message.reply_text(stats_text, parse_mode='Markdown')

    async def cmd_stats(self, update: Update, context: ContextTypes.DEFAULT_TYPE):
        """Handle /stats command - Show overall bot statistics (Admin only)"""
        user_id = update.effective_user.id

        if user_id not in config.ADMIN_IDS:
            await update.message.reply_text("❌ Only admins can use this command!")
            return

        total_users = len(self.user_scores)
        total_quizzes_attempted = sum(u['total_quizzes'] for u in self.user_scores.values())
        total_correct = sum(u['correct_answers'] for u in self.user_scores.values())
        total_wrong = sum(u['wrong_answers'] for u in self.user_scores.values())

        avg_accuracy = (total_correct / total_quizzes_attempted * 100) if total_quizzes_attempted > 0 else 0

        stats_text = f"""
📈 **BOT STATISTICS** 📈

👥 **Total Players:** {total_users}
📚 **Total Quizzes Available:** {len(self.quiz_data)}
📝 **Total Attempts:** {total_quizzes_attempted}

✅ **Total Correct:** {total_correct}
❌ **Total Wrong:** {total_wrong}
📊 **Average Accuracy:** {avg_accuracy:.2f}%

⚙️ **Settings:**
⏱️ Quiz Interval: {config.QUIZ_INTERVAL_SECONDS}s
⏰ Daily Times: {', '.join(config.DAILY_QUIZ_TIMES)}
💰 Points/Correct: {config.POINTS_PER_CORRECT_ANSWER}
        """

        await update.message.reply_text(stats_text, parse_mode='Markdown')

    # ============ BACKGROUND TASKS ============

    async def daily_quiz_scheduler(self):
        """Background scheduler with pre-quiz notifications and quiz execution"""
        print("⏰ Daily quiz scheduler with notifications started!")
        print(f"📅 Scheduled quiz times: {', '.join(config.DAILY_QUIZ_TIMES)}\n")

        sent_notifications = set()  # record of sent pre-alerts for the day
        sent_sessions = set()  # record of quiz sessions started

        while True:
            try:
                now = datetime.now()
                current_time = now.strftime("%H:%M")
                current_date = now.strftime("%Y-%m-%d")

                # ---- PRE-NOTIFICATION SECTION ----
                for quiz_time in config.DAILY_QUIZ_TIMES:
                    quiz_datetime = datetime.strptime(f"{current_date} {quiz_time}", "%Y-%m-%d %H:%M")
                    pre_time = (quiz_datetime - timedelta(minutes=config.PRE_NOTIFICATION_OFFSET_MINUTES)).strftime(
                        "%H:%M")
                    notify_key = f"notify-{current_date}-{quiz_time}"

                    if current_time == pre_time and notify_key not in sent_notifications:
                        topic = config.QUIZ_TOPICS.get(quiz_time, "General Quiz")
                        msg = (
                            f"📢 *Upcoming Quiz Alert*\n\n"
                            f"🧠 *Topic:* {topic}\n"
                            f"🕐 *Start Time:* {quiz_time}\n"
                            f"⏳ *Starts In:* 30 minutes\n\n"
                            f"📚 Prepare well — the quiz will test your understanding."
                        )
                        await self.bot.send_message(chat_id=config.GROUP_ID, text=msg, parse_mode="Markdown")
                        print(f"🔔 Pre-notification sent for {topic} ({quiz_time})")
                        sent_notifications.add(notify_key)

                # ---- QUIZ SESSION SECTION ----
                for quiz_time in config.DAILY_QUIZ_TIMES:
                    session_key = f"session-{current_date}-{quiz_time}"

                    if current_time == quiz_time and session_key not in sent_sessions and not self.is_quiz_session_active:
                        topic = config.QUIZ_TOPICS.get(quiz_time, "General Quiz")
                        print(f"\n⏰ [{current_time}] Starting quiz session for {topic}")
                        # Load quiz for this time
                        self.quiz_data = self.load_quiz_for_time(quiz_time)

                        if not self.quiz_data:
                            print(f"⚠️ No quiz data found for {quiz_time}")
                            continue

                        print(f"\n⏰ [{current_time}] Starting quiz session for {topic}")
                        await self.start_quiz_session(shuffle=True)

                        sent_sessions.add(session_key)
                        await asyncio.sleep(120)  # avoid duplicate triggers

                # Reset daily trackers at midnight
                if current_time == "00:00":
                    sent_notifications.clear()
                    sent_sessions.clear()
                    print("🔄 Daily notification/session trackers reset.")

                await asyncio.sleep(30)

            except Exception as e:
                print(f"❌ Error in daily scheduler: {e}")
                await asyncio.sleep(60)

    # ============ MAIN BOT RUNNER ============

    async def run(self):
        """Start the bot"""
        try:
            # Register command handlers
            self.app.add_handler(CommandHandler("start", self.cmd_start))
            self.app.add_handler(CommandHandler("help", self.cmd_help))
            self.app.add_handler(CommandHandler("quiz", self.cmd_quiz))
            self.app.add_handler(CommandHandler("startquiz", self.cmd_startquiz))
            self.app.add_handler(CommandHandler("stopquiz", self.cmd_stopquiz))
            self.app.add_handler(CommandHandler("leaderboard", self.cmd_leaderboard))
            self.app.add_handler(CommandHandler("mystats", self.cmd_mystats))
            self.app.add_handler(CommandHandler("stats", self.cmd_stats))

            # Register poll answer handler
            self.app.add_handler(PollAnswerHandler(self.handle_poll_answer))

            print("\n" + "=" * 60)
            print("🤖 QUIZ BOT STARTED SUCCESSFULLY!")
            print("=" * 60)
            print(f"📱 Group ID: {config.GROUP_ID}")
            print(f"📚 Total Quizzes Loaded: {len(self.quiz_data)}")
            print(f"👥 Total Users in Database: {len(self.user_scores)}")
            print(f"⏱️ Quiz Interval: {config.QUIZ_INTERVAL_SECONDS} seconds")
            print(f"📅 Daily Quiz Times: {', '.join(config.DAILY_QUIZ_TIMES)}")
            print(f"🔑 Admin IDs: {config.ADMIN_IDS}")
            print("=" * 60 + "\n")

            # Start background scheduler
            asyncio.create_task(self.daily_quiz_scheduler())

            # Initialize and start polling
            await self.app.initialize()
            await self.app.start()
            await self.app.updater.start_polling(drop_pending_updates=True)

            # Keep the bot running
            print("✅ Bot is running... Press Ctrl+C to stop\n")

            # Run forever until interrupted
            try:
                while True:
                    await asyncio.sleep(1)
            except (KeyboardInterrupt, SystemExit):
                print("\n🛑 Stopping bot...")
            finally:
                # Proper shutdown
                await self.app.updater.stop()
                await self.app.stop()
                await self.app.shutdown()

        except Exception as e:
            print(f"❌ Fatal error: {e}")
            raise


# ============ MAIN ENTRY POINT ============

if __name__ == "__main__":
    try:
        bot = QuizBot()
        asyncio.run(bot.run())
    except KeyboardInterrupt:
        print("\n\n🛑 Bot stopped by user")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")