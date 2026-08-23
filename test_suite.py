#!/usr/bin/env python3
import socket
import time
import sys

PORT = 6666
PASS = "sa"
HOST = "127.0.0.1"

class IRCTestClient:
    def __init__(self, name="client"):
        self.name = name
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(2.0)
        self.sock.connect((HOST, PORT))

    def send(self, msg):
        if not msg.endswith("\r\n"):
            msg += "\r\n"
        self.sock.sendall(msg.encode("utf-8"))

    def recv(self, timeout=1.0):
        self.sock.settimeout(timeout)
        data = ""
        try:
            while True:
                chunk = self.sock.recv(4096).decode("utf-8", errors="ignore")
                if not chunk:
                    break
                data += chunk
                if "\r\n" in data:
                    # Give a small pause to grab remaining if any
                    time.sleep(0.05)
                    self.sock.settimeout(0.1)
        except socket.timeout:
            pass
        return data

    def close(self):
        try:
            self.sock.close()
        except:
            pass

def run_tests():
    print("=== STARTING FT_IRC TEST SUITE ON PORT %d ===" % PORT)
    passed = 0
    total = 0

    def assert_test(name, condition, details=""):
        nonlocal passed, total
        total += 1
        if condition:
            passed += 1
            print(f"[PASS] {name}")
        else:
            print(f"[FAIL] {name} - {details}")

    # TEST 1: Authentication & Registration (PASS, NICK, USER)
    try:
        c1 = IRCTestClient("user1")
        # Send wrong pass first
        c1.send("PASS wrongpass")
        resp = c1.recv()
        assert_test("Wrong password check (464 ERR_PASSWDMISMATCH)", "464" in resp, f"Resp: {resp.strip()}")

        # Send correct pass
        c1.send(f"PASS {PASS}")
        c1.send("NICK alice")
        c1.send("USER alice 0 * :Alice Wonderland")
        resp = c1.recv()
        assert_test("Registration Welcome (001 RPL_WELCOME)", "001" in resp and "alice" in resp, f"Resp: {resp.strip()}")

        # TEST 2: Nick collision
        c2 = IRCTestClient("user2")
        c2.send(f"PASS {PASS}")
        c2.send("NICK alice")
        resp = c2.recv()
        assert_test("Nick collision check (433 ERR_NICKNAMEINUSE)", "433" in resp, f"Resp: {resp.strip()}")

        # Register c2 properly
        c2.send("NICK bob")
        c2.send("USER bob 0 * :Bob Builder")
        resp = c2.recv()
        assert_test("Second client registration", "001" in resp and "bob" in resp, f"Resp: {resp.strip()}")

        # TEST 3: JOIN and Channel Operator (+o) for channel creator
        c1.send("JOIN #42channel")
        resp_c1 = c1.recv()
        assert_test("Join channel (#42channel)", "JOIN :#42channel" in resp_c1 and "353" in resp_c1, f"Resp: {resp_c1.strip()}")
        assert_test("Channel creator is Operator (@alice in NAMES)", "@alice" in resp_c1, f"Resp: {resp_c1.strip()}")

        # Bob joins #42channel
        c2.send("JOIN #42channel")
        resp_c2 = c2.recv()
        resp_c1_bobjoin = c1.recv()
        assert_test("Second user joins channel", "JOIN :#42channel" in resp_c2, f"Resp: {resp_c2.strip()}")
        assert_test("Channel broadcast join to existing members", "bob" in resp_c1_bobjoin and "JOIN" in resp_c1_bobjoin, f"Resp: {resp_c1_bobjoin.strip()}")

        # TEST 4: PRIVMSG (Channel and User)
        c1.send("PRIVMSG #42channel :Hello Channel!")
        resp_c2_msg = c2.recv()
        assert_test("PRIVMSG to channel broadcast", "Hello Channel!" in resp_c2_msg and "PRIVMSG #42channel" in resp_c2_msg, f"Resp: {resp_c2_msg.strip()}")

        c2.send("PRIVMSG alice :Direct secret message")
        resp_c1_msg = c1.recv()
        assert_test("PRIVMSG direct to user", "Direct secret message" in resp_c1_msg and "PRIVMSG alice" in resp_c1_msg, f"Resp: {resp_c1_msg.strip()}")

        # TEST 5: TOPIC (+t mode)
        # Default topic restricted (+t), Bob (non-op) tries to change topic
        c2.send("TOPIC #42channel :Bob new topic")
        resp_c2_topic_fail = c2.recv()
        assert_test("Non-op cannot set topic in +t mode (482 ERR_CHANOPRIVSNEEDED)", "482" in resp_c2_topic_fail, f"Resp: {resp_c2_topic_fail.strip()}")

        # Alice (op) sets topic
        c1.send("TOPIC #42channel :Alice official topic")
        resp_c1_top = c1.recv()
        resp_c2_top = c2.recv()
        assert_test("Op sets topic broadcast", "TOPIC #42channel :Alice official topic" in (resp_c1_top + resp_c2_top), f"Resp: {resp_c1_top.strip()} | {resp_c2_top.strip()}")

        # TEST 6: MODE operations (+i, +k, +l, +o)
        # 6.1 Mode +k (channel key)
        c1.send("MODE #42channel +k secretkey")
        time.sleep(0.1)
        c1.recv()
        c2.recv()

        c3 = IRCTestClient("user3")
        c3.send(f"PASS {PASS}")
        c3.send("NICK charlie")
        c3.send("USER charlie 0 * :Charlie Brown")
        c3.recv()

        c3.send("JOIN #42channel wrongkey")
        resp_c3_key_fail = c3.recv()
        assert_test("Mode +k blocks join with wrong key (475 ERR_BADCHANNELKEY)", "475" in resp_c3_key_fail, f"Resp: {resp_c3_key_fail.strip()}")

        c3.send("JOIN #42channel secretkey")
        resp_c3_key_ok = c3.recv()
        assert_test("Mode +k allows join with correct key", "JOIN :#42channel" in resp_c3_key_ok, f"Resp: {resp_c3_key_ok.strip()}")

        # 6.2 Mode +o (give operator)
        c1.send("MODE #42channel +o bob")
        resp_mode_o = c1.recv() + c2.recv() + c3.recv()
        assert_test("Mode +o operator promotion broadcast", "+o bob" in resp_mode_o, f"Resp: {resp_mode_o.strip()}")

        # Bob (now op) changes topic
        c2.send("TOPIC #42channel :Bob is now op topic")
        resp_bob_topic = c1.recv() + c2.recv() + c3.recv()
        assert_test("Promoted op can now change topic", "Bob is now op topic" in resp_bob_topic, f"Resp: {resp_bob_topic.strip()}")

        # 6.3 Mode +i (Invite-only) & INVITE
        c4 = IRCTestClient("user4")
        c4.send(f"PASS {PASS}")
        c4.send("NICK dave")
        c4.send("USER dave 0 * :Dave")
        c4.recv()

        c1.send("MODE #42channel +i")
        time.sleep(0.1)
        c1.recv()

        c4.send("JOIN #42channel secretkey")
        resp_c4_inv_fail = c4.recv()
        assert_test("Mode +i blocks non-invited join (473 ERR_INVITEONLYCHAN)", "473" in resp_c4_inv_fail, f"Resp: {resp_c4_inv_fail.strip()}")

        # Alice invites Dave
        c1.send("INVITE dave #42channel")
        resp_c1_inv = c1.recv()
        resp_c4_inv = c4.recv()
        assert_test("INVITE command reply (341 RPL_INVITING)", "341" in resp_c1_inv, f"Resp: {resp_c1_inv.strip()}")
        assert_test("Target receives INVITE message", "INVITE dave :#42channel" in resp_c4_inv, f"Resp: {resp_c4_inv.strip()}")

        c4.send("JOIN #42channel secretkey")
        resp_c4_inv_ok = c4.recv()
        assert_test("Invited user successfully joins +i channel", "JOIN :#42channel" in resp_c4_inv_ok, f"Resp: {resp_c4_inv_ok.strip()}")

        # 6.4 KICK command
        c1.send("KICK #42channel charlie :Rule violation")
        resp_kick = c1.recv() + c2.recv() + c3.recv() + c4.recv()
        assert_test("KICK broadcast and execution", "KICK #42channel charlie :Rule violation" in resp_kick, f"Resp: {resp_kick.strip()}")

        # 6.5 Mode +l (User Limit)
        c1.send("MODE #42channel +l 3")
        time.sleep(0.1)
        c1.recv()

        c5 = IRCTestClient("user5")
        c5.send(f"PASS {PASS}")
        c5.send("NICK eve")
        c5.send("USER eve 0 * :Eve")
        c5.recv()

        # Alice invites eve so +i doesn't block, but +l should block (current members: alice, bob, dave = 3)
        c1.send("INVITE eve #42channel")
        c1.recv()
        c5.recv()
        c5.send("JOIN #42channel secretkey")
        resp_c5_limit = c5.recv()
        assert_test("Mode +l user limit blocks entry (471 ERR_CHANNELISFULL)", "471" in resp_c5_limit, f"Resp: {resp_c5_limit.strip()}")

        # TEST 7: Packet fragmentation / nc multi-chunk test
        c_nc = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        c_nc.connect((HOST, PORT))
        # Send chunk 1
        c_nc.sendall(b"PA")
        time.sleep(0.1)
        c_nc.sendall(f"SS {PASS}\r\nNI".encode("utf-8"))
        time.sleep(0.1)
        c_nc.sendall(b"CK frank\r\nUSER frank 0 * :Frank\r\n")
        time.sleep(0.2)
        resp_nc = c_nc.recv(4096).decode("utf-8", errors="ignore")
        assert_test("Fragmented / partial TCP packet parsing", "001" in resp_nc and "frank" in resp_nc, f"Resp: {resp_nc.strip()}")
        c_nc.close()

        # Clean up clients
        c1.send("QUIT :Bye")
        c2.send("QUIT :Bye")
        c3.send("QUIT :Bye")
        c4.send("QUIT :Bye")
        c5.send("QUIT :Bye")
        time.sleep(0.2)
        c1.close()
        c2.close()
        c3.close()
        c4.close()
        c5.close()

    except Exception as e:
        print(f"[ERROR] Exception during test execution: {e}")

    print("\n" + "="*50)
    print(f"RESULTS: {passed}/{total} tests passed.")
    print("="*50)

if __name__ == "__main__":
    run_tests()
