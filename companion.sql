CREATE TABLE IF NOT EXISTS companion_consents(user_id INTEGER REFERENCES users(id),version TEXT NOT NULL,accepted INTEGER NOT NULL,PRIMARY KEY(user_id,version));
CREATE TABLE IF NOT EXISTS companion_memberships(user_id INTEGER PRIMARY KEY REFERENCES users(id),price INTEGER NOT NULL,period_end INTEGER NOT NULL,renew INTEGER NOT NULL CHECK(renew IN(0,1)),cycle INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS companion_charges(user_id INTEGER REFERENCES users(id),cycle INTEGER NOT NULL,amount INTEGER NOT NULL,created INTEGER NOT NULL,PRIMARY KEY(user_id,cycle));
CREATE TABLE IF NOT EXISTS companion_turns(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),topic TEXT NOT NULL,reply TEXT NOT NULL,created INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS companion_turn_owner ON companion_turns(user_id,id);
CREATE TABLE IF NOT EXISTS companion_usage(user_id INTEGER REFERENCES users(id),day TEXT NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(user_id,day));
CREATE TABLE IF NOT EXISTS companion_safety(day TEXT NOT NULL,category TEXT NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(day,category));
CREATE TABLE IF NOT EXISTS companion_goals(id INTEGER PRIMARY KEY,user_id INTEGER NOT NULL REFERENCES users(id),domain TEXT NOT NULL,days INTEGER NOT NULL,minutes INTEGER NOT NULL,created TEXT NOT NULL,due TEXT NOT NULL,blocker TEXT NOT NULL DEFAULT 'none');
CREATE INDEX IF NOT EXISTS companion_goal_owner ON companion_goals(user_id,id);
CREATE TABLE IF NOT EXISTS companion_steps(goal_id INTEGER NOT NULL REFERENCES companion_goals(id) ON DELETE CASCADE,ordinal INTEGER NOT NULL,due TEXT NOT NULL,done INTEGER NOT NULL CHECK(done IN(0,1)),PRIMARY KEY(goal_id,ordinal));
CREATE TABLE IF NOT EXISTS companion_intakes(
 user_id INTEGER PRIMARY KEY REFERENCES users(id), appointment_id INTEGER NOT NULL UNIQUE REFERENCES appointments(id), version TEXT NOT NULL,
 domain TEXT, days INTEGER, minutes INTEGER, blocker TEXT, style TEXT, cadence TEXT, approved INTEGER, confirmed INTEGER, revision INTEGER NOT NULL DEFAULT 0,
 goal_id INTEGER REFERENCES companion_goals(id) ON DELETE SET NULL
);
CREATE TABLE IF NOT EXISTS companion_memory(user_id INTEGER PRIMARY KEY REFERENCES users(id),enabled INTEGER NOT NULL CHECK(enabled IN(0,1)),nonce TEXT NOT NULL,goal_id INTEGER REFERENCES companion_goals(id) ON DELETE SET NULL,intent TEXT,updated INTEGER);
CREATE TABLE IF NOT EXISTS companion_provider_usage(user_id INTEGER NOT NULL REFERENCES users(id),day TEXT NOT NULL,count INTEGER NOT NULL,PRIMARY KEY(user_id,day));
CREATE TABLE IF NOT EXISTS companion_intake_payments(
 appointment_id INTEGER PRIMARY KEY REFERENCES appointments(id), user_id INTEGER NOT NULL REFERENCES users(id), amount INTEGER NOT NULL CHECK(amount>0), created INTEGER NOT NULL, refunded INTEGER, CHECK(refunded IS NULL OR refunded>=created)
);
CREATE INDEX IF NOT EXISTS intake_payment_owner ON companion_intake_payments(user_id,appointment_id);
