"""Synthetic provider. Only touches the database in the lab's temporary directory."""
import argparse
import json
import os
import sqlite3
import sys

def connect(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE IF NOT EXISTS effects (seq INTEGER PRIMARY KEY, task TEXT NOT NULL)")
    db.commit()
    return db

def main():
    p = argparse.ArgumentParser()
    p.add_argument("db")
    p.add_argument("task")
    p.add_argument("mode", choices=["plain", "keyed"])
    p.add_argument("fault", choices=["none", "before-effect", "lost-ack", "bad-ack"])
    a = p.parse_args()
    db = connect(a.db)
    if a.fault == "before-effect":
        os._exit(71)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if a.mode == "plain" or not db.execute("SELECT 1 FROM effects WHERE task=?", (a.task,)).fetchone():
            db.execute("INSERT INTO effects(task) VALUES (?)", (a.task,))
    if a.fault == "lost-ack":
        os._exit(72)
    if a.fault == "bad-ack":
        print(json.dumps({"status":"ok","task":"other-task"}), flush=True)
        return
    print(json.dumps({"status":"ok","task":a.task}), flush=True)

if __name__ == "__main__":
    main()
