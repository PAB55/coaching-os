\set ON_ERROR_STOP on
-- Disposable PostgreSQL 16 database only. No application data, provider or migration.
BEGIN;
CREATE SCHEMA coaching_rehearsal;
SET LOCAL search_path = coaching_rehearsal, pg_catalog;
\ir schema.sql
DO $$
DECLARE
    uid bigint; uid2 bigint; lid bigint; sid bigint; aid bigint; aid2 bigint;
    pid bigint; pch bigint; sub bigint; gid bigint; gid2 bigint;
BEGIN
    IF (SELECT count(*) FROM pg_tables WHERE schemaname='coaching_rehearsal') <> 67 THEN
        RAISE EXCEPTION 'unexpected table count';
    END IF;
    INSERT INTO users(email,name,password,role) VALUES ('client@example.test','Fixture','not-a-login','client') RETURNING id INTO uid;
    INSERT INTO users(email,name,password,role) VALUES ('other@example.test','Fixture 2','not-a-login','client') RETURNING id INTO uid2;
    IF uid = uid2 THEN RAISE EXCEPTION 'identity failure'; END IF;
    IF (SELECT created FROM users WHERE id=uid) !~ '^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$' THEN RAISE EXCEPTION 'timestamp format'; END IF;
    INSERT INTO leads(name,email,region,interest,source) VALUES ('Fixture','lead@example.test','NY','Career planning','test') RETURNING id INTO lid;
    UPDATE leads SET stage='contacted' WHERE id=lid;
    UPDATE leads SET stage='contacted' WHERE id=lid;
    IF (SELECT count(*) FROM lead_events WHERE lead_id=lid) <> 2 THEN RAISE EXCEPTION 'lead trigger count'; END IF;
    INSERT INTO slots(starts,ends,kind) VALUES ('2030-01-01T15:00:00+00:00','2030-01-01T16:00:00+00:00','session') RETURNING id INTO sid;
    INSERT INTO appointments(user_id,slot_id,status) VALUES (uid,sid,'booked') RETURNING id INTO aid;
    BEGIN
        INSERT INTO appointments(user_id,slot_id,status) VALUES (uid2,sid,'booked');
        RAISE EXCEPTION 'duplicate slot accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        INSERT INTO appointments(user_id,lead_id,slot_id,status) VALUES (uid,lid,sid,'cancelled');
        RAISE EXCEPTION 'invalid appointment participant accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    UPDATE appointments SET status='cancelled' WHERE id=aid;
    INSERT INTO appointments(user_id,slot_id,status) VALUES (uid2,sid,'booked') RETURNING id INTO aid2;
    IF aid=aid2 THEN RAISE EXCEPTION 'reused appointment id'; END IF;
    INSERT INTO programs(name,description,price,credits,cadence) VALUES ('Fixture','Fixture',10000,4,'monthly') RETURNING id INTO pid;
    INSERT INTO subscriptions(user_id,program_id,amount,credits,status) VALUES (uid,pid,10000,4,'active') RETURNING id INTO sub;
    BEGIN
        INSERT INTO subscriptions(user_id,program_id,amount,credits,status) VALUES (uid,pid,10000,4,'past_due');
        RAISE EXCEPTION 'duplicate active subscription';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO purchases(user_id,program_id,amount,credits,status,event_id) VALUES (uid,pid,10000,4,'paid','fixture-event') RETURNING id INTO pch;
    INSERT INTO subscription_cycles VALUES(sub,1,pch);
    BEGIN
        INSERT INTO subscription_cycles VALUES(sub,2,pch);
        RAISE EXCEPTION 'duplicate cycle payment';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    INSERT INTO companion_goals(user_id,domain,days,minutes,created,due) VALUES (uid,'career',30,15,'2030-01-01','2030-01-31') RETURNING id INTO gid;
    INSERT INTO companion_steps VALUES(gid,1,'2030-01-03',0);
    INSERT INTO companion_step_events(user_id,goal_id,ordinal,done,day) VALUES(uid,gid,1,1,'2030-01-03');
    DELETE FROM companion_goals WHERE id=gid;
    IF EXISTS (SELECT 1 FROM companion_step_events WHERE goal_id=gid) THEN RAISE EXCEPTION 'cascade failure'; END IF;
    BEGIN
        INSERT INTO companion_steps VALUES(gid,1,'2030-01-03',0);
        RAISE EXCEPTION 'orphan step accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    -- Feedback: same-day uniqueness, default, checked values and scoped cascades.
    INSERT INTO companion_goals(user_id,domain,days,minutes,created,due) VALUES (uid,'career',30,15,'2030-01-01','2030-01-31') RETURNING id INTO gid;
    INSERT INTO companion_goals(user_id,domain,days,minutes,created,due) VALUES (uid2,'career',30,15,'2030-01-01','2030-01-31') RETURNING id INTO gid2;
    INSERT INTO companion_checkins(user_id,day,available,worked,status,blocker) VALUES
        (uid,'2030-01-03',15,0,'planned','time'),(uid2,'2030-01-03',15,0,'planned','time');
    INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token)
        VALUES(uid,'2030-01-03',gid,'time','helpful','synthetic');
    IF (SELECT tactic FROM companion_coaching_feedback WHERE user_id=uid) IS DISTINCT FROM 'unspecified' THEN
        RAISE EXCEPTION 'feedback default attribution';
    END IF;
    BEGIN
        INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token)
            VALUES(uid,'2030-01-03',gid,'time','helpful','synthetic');
        RAISE EXCEPTION 'duplicate daily feedback accepted';
    EXCEPTION WHEN unique_violation THEN NULL;
    END;
    BEGIN
        UPDATE companion_coaching_feedback SET rating='invalid' WHERE user_id=uid;
        RAISE EXCEPTION 'invalid feedback rating accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE companion_coaching_feedback SET blocker='invalid' WHERE user_id=uid;
        RAISE EXCEPTION 'invalid feedback blocker accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE companion_coaching_feedback SET tactic='invalid' WHERE user_id=uid;
        RAISE EXCEPTION 'invalid feedback tactic accepted';
    EXCEPTION WHEN check_violation THEN NULL;
    END;
    BEGIN
        UPDATE companion_coaching_feedback SET day='2030-01-04' WHERE user_id=uid;
        RAISE EXCEPTION 'feedback without check-in accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    BEGIN
        UPDATE companion_coaching_feedback SET goal_id=gid2+1000000 WHERE user_id=uid;
        RAISE EXCEPTION 'feedback without goal accepted';
    EXCEPTION WHEN foreign_key_violation THEN NULL;
    END;
    INSERT INTO companion_coaching_feedback(user_id,day,goal_id,blocker,rating,token,tactic)
        VALUES(uid2,'2030-01-03',gid2,'time','not_helpful','synthetic','alternative_v1');
    -- Test rollback of each parent cascade inside a PL/pgSQL subtransaction.
    BEGIN
        DELETE FROM companion_checkins WHERE user_id=uid AND day='2030-01-03';
        IF EXISTS(SELECT 1 FROM companion_coaching_feedback WHERE user_id=uid) OR NOT EXISTS(SELECT 1 FROM companion_coaching_feedback WHERE user_id=uid2) THEN
            RAISE EXCEPTION 'feedback check-in cascade not scoped';
        END IF;
        RAISE EXCEPTION USING ERRCODE='P1234', MESSAGE='intentional feedback rollback';
    EXCEPTION WHEN SQLSTATE 'P1234' THEN NULL;
    END;
    IF (SELECT count(*) FROM companion_coaching_feedback) <> 2 THEN RAISE EXCEPTION 'feedback check-in rollback failed'; END IF;
    BEGIN
        DELETE FROM companion_goals WHERE id=gid2;
        IF EXISTS(SELECT 1 FROM companion_coaching_feedback WHERE user_id=uid2) OR NOT EXISTS(SELECT 1 FROM companion_coaching_feedback WHERE user_id=uid) THEN
            RAISE EXCEPTION 'feedback goal cascade not scoped';
        END IF;
        RAISE EXCEPTION USING ERRCODE='P1234', MESSAGE='intentional feedback rollback';
    EXCEPTION WHEN SQLSTATE 'P1234' THEN NULL;
    END;
    IF (SELECT count(*) FROM companion_coaching_feedback) <> 2 THEN RAISE EXCEPTION 'feedback goal rollback failed'; END IF;
    DELETE FROM companion_checkins WHERE user_id=uid AND day='2030-01-03';
    IF EXISTS(SELECT 1 FROM companion_coaching_feedback WHERE user_id=uid) OR NOT EXISTS(SELECT 1 FROM companion_coaching_feedback WHERE user_id=uid2) THEN
        RAISE EXCEPTION 'feedback check-in deletion failed';
    END IF;
    DELETE FROM companion_goals WHERE id=gid2;
    IF EXISTS(SELECT 1 FROM companion_coaching_feedback) THEN RAISE EXCEPTION 'feedback goal deletion failed'; END IF;
    INSERT INTO course_media(id,course,title,mime,size,digest,content) VALUES('fixture','fixture','Fixture','application/pdf',3,'fixture',decode('010203','hex'));
    IF NOT EXISTS(SELECT 1 FROM course_media WHERE id='fixture' AND octet_length(content)=3 AND created>0) THEN RAISE EXCEPTION 'bytea/epoch failure'; END IF;
END;
$$;
ROLLBACK;
\echo PostgreSQL schema rehearsal passed; all fixtures rolled back. Runtime remains SQLite.
