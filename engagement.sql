CREATE TABLE IF NOT EXISTS companion_checkins(user_id INTEGER REFERENCES users(id),day TEXT NOT NULL,available INTEGER NOT NULL CHECK(available BETWEEN 0 AND 120),worked INTEGER NOT NULL CHECK(worked BETWEEN 0 AND 240),status TEXT NOT NULL,blocker TEXT NOT NULL,PRIMARY KEY(user_id,day));
CREATE TABLE IF NOT EXISTS companion_step_events(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),goal_id INTEGER NOT NULL,ordinal INTEGER NOT NULL,done INTEGER NOT NULL CHECK(done IN(0,1)),day TEXT NOT NULL,FOREIGN KEY(goal_id,ordinal) REFERENCES companion_steps(goal_id,ordinal) ON DELETE CASCADE);
CREATE INDEX IF NOT EXISTS companion_event_owner ON companion_step_events(user_id,day);
CREATE TABLE IF NOT EXISTS companion_reminder_prefs(user_id INTEGER PRIMARY KEY REFERENCES users(id),cadence TEXT NOT NULL CHECK(cadence IN('daily','weekly')));
CREATE TABLE IF NOT EXISTS companion_course_catalog(course TEXT PRIMARY KEY,enabled INTEGER NOT NULL CHECK(enabled IN(0,1)));
CREATE TABLE IF NOT EXISTS companion_enrollments(user_id INTEGER REFERENCES users(id),course TEXT NOT NULL,PRIMARY KEY(user_id,course));
CREATE TABLE IF NOT EXISTS companion_course_progress(user_id INTEGER NOT NULL,course TEXT NOT NULL,lesson INTEGER NOT NULL,PRIMARY KEY(user_id,course,lesson),FOREIGN KEY(user_id,course) REFERENCES companion_enrollments(user_id,course) ON DELETE CASCADE);
