from fastapi.testclient import TestClient
import threading
from sqlalchemy import select, delete, func

from app.main import app
from app.models import Friendship, Message, ConversationMember, Conversation, User
from app.database import SessionLocal
from tests.test_auth import auth,account #noqa: F401
from tests.test_friends import new_account, login, befriend
from app.chat import find_conversation

def test_start_conversation(auth, account):
    anna, _ = auth
    anna_id = login(anna, account)

    with TestClient(app, base_url = "https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        response = anna.post("/api/conversations", json = {"user_id": ben_id})
        assert response.status_code == 201
        conv = response.json()
        assert conv["other_user_id"] == ben_id

        again = ben.post("/api/conversations", json = {"user_id": anna_id})
        assert again.json()["id"] == conv["id"]
        assert again.json()["other_user_id"] == anna_id

def test_start_conversation_requires_friendship(auth, account):
    anna, _ = auth
    anna_id = login(anna, account)

    with TestClient(app, base_url="https://testserver") as ben:
        ben_id = login(ben, new_account())

        assert anna.post("/api/conversations", json={"user_id": ben_id}).status_code == 403

    assert anna.post("/api/conversations", json={"user_id": anna_id}).status_code == 422
    assert anna.post("/api/conversations", json={"user_id": 999999}).status_code == 404

def test_send_message(auth, account):
    anna, _ = auth
    anna_id = login(anna, account)

    with TestClient(app, base_url = "https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

        response = anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo ben"})
        assert response.status_code == 201
        msg = response.json()
        assert msg["sender_id"] == anna_id
        assert msg["body"] == "hallo ben"
        assert msg["conversation_id"] == conv_id

        assert anna.post(f"/api/conversations/{conv_id}/messages", json = {"body": "   "}).status_code == 422

def test_send_message_requires_membership(auth, account):
    anna, _ = auth
    login(anna, account)

    with TestClient(app, base_url = "https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

        with TestClient(app, base_url = "https://testserver") as clara:
            login(clara, new_account())

            response = clara.post(f"/api/conversations/{conv_id}/messages", json = {"body": "hallo ben and anna"})
            assert response.status_code == 404


def test_send_massage_after_unfriend(auth, account):
    anna, _ = auth
    login(anna, account)

    with TestClient(app, base_url = "https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

        response = anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo ben"})
        assert response.status_code == 201
        assert anna.delete(f"/api/friends/{ben_id}").status_code == 204
        response = anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo ben"})
        assert response.status_code == 403
        response = ben.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo anna"})
        assert response.status_code == 403

def test_list_message(auth, account):
    anna, _ = auth
    login(anna, account)

    with TestClient(app, base_url = "https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

        anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo ben"})
        anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo anna"})
        anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "how are you"})
        anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "fine"})

        response = anna.get(f'/api/conversations/{conv_id}/messages').json()

        messages = []
        for m in response:
            messages.append(m["body"])

        assert messages == ["fine", "how are you", "hallo anna", "hallo ben"]
        assert len(response) == 4
        assert anna.delete(f"/api/friends/{ben_id}").status_code == 204
        response = anna.get(f'/api/conversations/{conv_id}/messages').json()
        assert len(response) == 4


def test_list_conversations(auth, account):
    anna, _ = auth
    anna_id = login(anna, account)

    with TestClient(app, base_url="https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        anna.post("/api/conversations", json={"user_id": ben_id})

        with TestClient(app, base_url="https://testserver") as clara:
            clara_id = login(clara, new_account())
            befriend(anna, clara, clara_id)
            anna.post("/api/conversations", json={"user_id": clara_id})

            response = anna.get("/api/conversations")
            assert response.status_code == 200
            ids = []
            for c in response.json():
                ids.append(c["other_user_id"])
            assert sorted(ids) == sorted([ben_id, clara_id])

        ben_list = ben.get("/api/conversations").json()
        assert len(ben_list) == 1
        assert ben_list[0]["other_user_id"] == anna_id


def test_unread_count(auth, account):
    anna, _ = auth
    login(anna, account)

    with TestClient(app, base_url="https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

        ben.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo anna"})
        ben.post(f"/api/conversations/{conv_id}/messages", json={"body": "bist du da?"})

        assert anna.get("/api/conversations").json()[0]["unread_count"] == 2
        assert ben.get("/api/conversations").json()[0]["unread_count"] == 0

        assert anna.post(f"/api/conversations/{conv_id}/read").status_code == 204
        assert anna.get("/api/conversations").json()[0]["unread_count"] == 0


def test_list_messages_before(auth, account):
    anna, _ = auth
    login(anna, account)

    with TestClient(app, base_url="https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

        for text in ["eins", "zwei", "drei"]:
            anna.post(f"/api/conversations/{conv_id}/messages", json={"body": text})

        newest = anna.get(f"/api/conversations/{conv_id}/messages").json()[0]
        assert newest["body"] == "drei"

        older = anna.get(f"/api/conversations/{conv_id}/messages?before={newest['id']}").json()
        bodies = []
        for m in older:
            bodies.append(m["body"])
        assert bodies == ["zwei", "eins"]

        assert anna.get(f"/api/conversations/{conv_id}/messages?before=999999").status_code == 404

def test_list_messages_after(auth, account):
    anna, _ = auth
    login(anna, account)

    with TestClient(app, base_url="https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]
        first = anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "first msg"}).json()
        for msg in ["secend msg", "third msg"]:
            anna.post(f"/api/conversations/{conv_id}/messages", json={"body": msg})
        
        missed = ben.get(f"/api/conversations/{conv_id}/messages?after={first['id']}").json()
        assert [m["body"] for m in missed] == ["secend msg", "third msg"]
        last = missed[-1]["id"]
        assert ben.get(f"/api/conversations/{conv_id}/messages?after={last}").json() == []
        assert ben.get(f"/api/conversations/{conv_id}/messages?after=999999").status_code == 404
        assert ben.get(f"/api/conversations/{conv_id}/messages?after={last}&before={last}").status_code == 400
def test_send_message_missing_member(auth, account):
    anna, db = auth
    anna_id = login(anna, account)
    with TestClient(app, base_url="https://testserver") as ben:
        ben_id = login(ben, new_account())
        befriend(anna, ben, ben_id)
        conv_id = anna.post("/api/conversations/", json={"user_id": ben_id}).json()["id"]

        db.execute(delete(ConversationMember).where(
                ConversationMember.conversation_id == conv_id,
                ConversationMember.user_id == ben_id
            ))
        db.commit()
        
        response = anna.post(f"/api/conversations/{conv_id}/messages", json={"body": "hallo ben"})
        assert response.status_code == 404
        
        count = db.scalar(select(func.count()).select_from(Message).where(
            Message.conversation_id == conv_id
        ))
        assert count == 0

def friendship_query(first_id, second_id):
    user_a_id, user_b_id = sorted((first_id, second_id))
    return select(Friendship).where(
        Friendship.user_a_id == user_a_id,
        Friendship.user_b_id == user_b_id,
    )

def test_unfriend_waits_for_locked_friendship():
    ids, conv_id = [], None
    with TestClient(app, base_url="https://testserver") as anna, \
         TestClient(app, base_url="https://testserver") as ben:
        try:
            anna_id = login(anna, new_account()); ids.append(anna_id)
            ben_id = login(ben, new_account()); ids.append(ben_id)
            befriend(anna, ben, ben_id)
            conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]

            result = {}
            def remove_friend():
                result["status"] = anna.delete(f"/api/friends/{ben_id}").status_code

            with SessionLocal() as db:
                db.scalar(friendship_query(anna_id, ben_id).with_for_update())
                t = threading.Thread(target=remove_friend)
                t.start()
                t.join(timeout=0.5)
                assert t.is_alive()
                db.commit()
            t.join()
            assert result["status"] == 204
        finally:
            with SessionLocal() as db:
                if conv_id is not None:
                    db.execute(delete(Conversation).where(Conversation.id == conv_id))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
        
            
def test_send_fails_when_unfriend_holds_lock():    
    ids, conv_id = [], None
    with TestClient(app, base_url="https://testserver") as anna, \
         TestClient(app, base_url="https://testserver") as ben:
        try: 
            anna_id = login(anna, new_account()); ids.append(anna_id)
            ben_id = login(ben, new_account()); ids.append(ben_id)
            befriend(anna, ben, ben_id)
            conv_id = anna.post("/api/conversations", json={"user_id": ben_id}).json()["id"]      
            result = {}
            
            def send():
                result["status"] = anna.post(
                    f"/api/conversations/{conv_id}/messages", json={"body": "hallo"}
                ).status_code

            with SessionLocal() as db:
                db.delete(db.scalar(friendship_query(anna_id, ben_id)))
                db.flush()
                t = threading.Thread(target=send)
                t.start()
                t.join(timeout=0.5)
                assert t.is_alive()
                db.commit()
            t.join()
            assert result["status"] == 403
            with SessionLocal() as db:
                count = db.scalar(select(func.count()).select_from(Message).where(
                    Message.conversation_id == conv_id
                ))
            assert count == 0

        finally:
            with SessionLocal() as db:
                if conv_id is not None:
                    db.execute(delete(Conversation).where(Conversation.id == conv_id))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()

def test_start_conversation_fails_when_unfriend_holds_lock():
    ids, conv_id = [], None
    with TestClient(app, base_url="https://testserver") as anna, \
         TestClient(app, base_url="https://testserver") as ben:
        try: 
            anna_id = login(anna, new_account()); ids.append(anna_id)
            ben_id = login(ben, new_account()); ids.append(ben_id)
            befriend(anna, ben, ben_id)
            result = {}
            
            def start():
                result["status"] = anna.post(
                    f"/api/conversations/", json={'user_id': ben_id}
                ).status_code

            with SessionLocal() as db:
                db.delete(db.scalar(friendship_query(anna_id, ben_id)))
                db.flush()
                t = threading.Thread(target=start)
                t.start()
                t.join(timeout=0.5)
                assert t.is_alive()
                db.commit()
            t.join()
            assert result["status"] == 403
            with SessionLocal() as db:
                assert find_conversation(db, anna_id, ben_id) is None
            

        finally:
            with SessionLocal() as db:
                if conv_id is not None:
                    db.execute(delete(Conversation).where(Conversation.id == conv_id))
                db.execute(delete(User).where(User.id.in_(ids)))
                db.commit()
