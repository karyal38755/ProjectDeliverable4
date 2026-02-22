import os
import sys
import shlex
import subprocess
import time
import threading
import random
from collections import deque, OrderedDict
import heapq

# ----------------------------
# USER AUTHENTICATION & PERMISSIONS
# ----------------------------
users = {
    "admin": {"password": "admin123", "level": "admin"},
    "guest": {"password": "guest", "level": "standard"}
}

current_user = None

def authenticate():
    global current_user
    for _ in range(3):
        username = input("Username: ").strip()
        password = input("Password: ").strip()
        if username in users and users[username]["password"] == password:
            current_user = username
            print(f"Welcome, {current_user} ({users[current_user]['level']})")
            return True
        else:
            print("Invalid credentials")
    print("Too many failed attempts. Exiting.")
    sys.exit(0)

def check_permission(file_path, mode="r"):
    """Simulate file permission: admin can do anything, standard can't write system files"""
    if current_user is None:
        return False
    if users[current_user]["level"] == "admin":
        return True
    system_files = ["/etc", "/bin", "/usr"]
    if any(file_path.startswith(path) for path in system_files):
        if mode in ("w", "x"):
            print("Permission denied")
            return False
    return True

# ----------------------------
# MEMORY MANAGEMENT
# ----------------------------
class MemoryManager:
    def __init__(self, frames=3, algorithm="FIFO"):
        self.frames = frames
        self.algorithm = algorithm
        self.page_faults = 0
        if algorithm == "FIFO":
            self.memory = []
            self.queue = deque()
        else:
            self.memory = OrderedDict()

    def request_page(self, pid, page):
        key = (pid, page)
        if self.algorithm == "FIFO":
            if key in self.memory:
                print(f"[MEM] HIT {key}")
                return
            self.page_faults += 1
            print(f"[MEM] FAULT {key}")
            if len(self.memory) >= self.frames:
                victim = self.queue.popleft()
                self.memory.remove(victim)
                print(f"[MEM] Replaced {victim}")
            self.memory.append(key)
            self.queue.append(key)
        else:
            if key in self.memory:
                print(f"[MEM] HIT {key}")
                self.memory.move_to_end(key)
                return
            self.page_faults += 1
            print(f"[MEM] FAULT {key}")
            if len(self.memory) >= self.frames:
                victim, _ = self.memory.popitem(last=False)
                print(f"[MEM] Replaced {victim}")
            self.memory[key] = True

    def stats(self):
        print(f"Page Faults: {self.page_faults}")
        if self.algorithm == "FIFO":
            print("Frames:", self.memory)
        else:
            print("Frames:", list(self.memory.keys()))

memory_manager = None

# ----------------------------
# PROCESS AND JOBS
# ----------------------------
job_id_counter = 1
job_table = {}
rr_queue = deque()
priority_queue = []
TIME_SLICE = 2

class SimProcess:
    def __init__(self, cmd, pid, duration=5, priority=1):
        self.cmd = cmd
        self.pid = pid
        self.remaining = duration
        self.priority = priority
        self.finished = False
    def __lt__(self, other):
        return self.priority < other.priority
    def simulate_memory_usage(self):
        if memory_manager:
            page = random.randint(1,5)
            memory_manager.request_page(self.pid, page)

def add_background_job(tokens, duration=5, priority=1):
    global job_id_counter
    pid = job_id_counter
    job = SimProcess(tokens, pid, duration, priority)
    job_table[pid] = job
    job_id_counter += 1
    rr_queue.append(job)
    heapq.heappush(priority_queue, job)
    print(f"[{pid}] {tokens} started in background")

def show_jobs():
    for pid, job in job_table.items():
        status = "finished" if job.finished else "running"
        print(f"[{pid}] {job.cmd} - {status}")

# ----------------------------
# BUILTINS
# ----------------------------
def handle_builtin(tokens):
    try:
        command = tokens[0]
        if command == "cd":
            os.chdir(tokens[1] if len(tokens) > 1 else os.path.expanduser("~"))
        elif command == "pwd":
            print(os.getcwd())
        elif command == "exit":
            sys.exit(0)
        elif command == "echo":
            print(" ".join(tokens[1:]))
        elif command == "clear":
            os.system("clear")
        elif command == "ls":
            print("  ".join(os.listdir(".")))
        elif command == "cat":
            if not check_permission(tokens[1], "r"):
                return
            with open(tokens[1], "r") as f:
                print(f.read())
        elif command == "mkdir":
            if not check_permission(tokens[1], "w"):
                return
            os.makedirs(tokens[1])
        elif command == "rmdir":
            if not check_permission(tokens[1], "w"):
                return
            os.rmdir(tokens[1])
        elif command == "rm":
            if not check_permission(tokens[1], "w"):
                return
            os.remove(tokens[1])
        elif command == "touch":
            if not check_permission(tokens[1], "w"):
                return
            open(tokens[1], "a").close()
        elif command == "kill":
            os.kill(int(tokens[1]), 9)
    except Exception as e:
        print("Error:", e)

def is_builtin(tokens):
    return tokens[0] in {"cd","pwd","exit","echo","clear","ls","cat","mkdir","rmdir","rm","touch","kill"}

# ----------------------------
# SCHEDULING
# ----------------------------
def round_robin_schedule():
    print("\n--- Round Robin ---")
    while rr_queue:
        job = rr_queue.popleft()
        if job.finished:
            continue
        run_time = min(TIME_SLICE, job.remaining)
        print(f"[RR] Running {job.cmd} pid={job.pid} for {run_time}s")
        start = time.time()
        while time.time() - start < run_time:
            time.sleep(0.5)
            job.simulate_memory_usage()
        job.remaining -= run_time
        if job.remaining > 0:
            rr_queue.append(job)
        else:
            job.finished = True
            print(f"[RR] Process {job.pid} finished")

def priority_schedule():
    print("\n--- Priority Scheduling ---")
    heapq.heapify(priority_queue)
    while priority_queue:
        job = heapq.heappop(priority_queue)
        if job.finished:
            continue
        print(f"[PRIORITY] Running {job.cmd} pid={job.pid} pr={job.priority}")
        while job.remaining > 0:
            time.sleep(0.5)
            job.simulate_memory_usage()
            job.remaining -= 0.5
        job.finished = True
        print(f"[PRIORITY] Process {job.pid} finished")

# ----------------------------
# PIPING
# ----------------------------
def run_piped_commands(raw_line):
    commands = [shlex.split(cmd.strip()) for cmd in raw_line.split("|")]
    prev = None
    for cmd in commands:
        if is_builtin(cmd):
            if prev:
                print("Piping to built-in is limited in this demo")
            handle_builtin(cmd)
            prev = None
        else:
            prev = subprocess.Popen(cmd, stdin=prev.stdout if prev else None, stdout=subprocess.PIPE)
    if prev:
        output, _ = prev.communicate()
        if output:
            print(output.decode(), end="")

# ----------------------------
# SHELL LOOP
# ----------------------------
def shell_loop():
    global TIME_SLICE, memory_manager
    authenticate()
    while True:
        raw = input(f"{current_user}@sim-shell> ").strip()
        if not raw:
            continue
        background = False
        if raw.endswith("&"):
            background = True
            raw = raw[:-1].strip()
        if "|" in raw:
            run_piped_commands(raw)
            continue
        tokens = shlex.split(raw)
        if not tokens:
            continue
        # Scheduling
        if tokens[0] == "round-robin":
            if len(tokens) > 1:
                TIME_SLICE = float(tokens[1])
            round_robin_schedule()
            continue
        if tokens[0] == "priority":
            priority_schedule()
            continue
        if tokens[0] == "jobs":
            show_jobs()
            continue
        # Memory
        if tokens[0] == "memory":
            memory_manager = MemoryManager(int(tokens[2]), tokens[1])
            print("Memory initialized")
            continue
        if tokens[0] == "memstat":
            if memory_manager:
                memory_manager.stats()
            continue
        # Background job
        if background:
            add_background_job(tokens)
        else:
            if is_builtin(tokens):
                handle_builtin(tokens)
            else:
                try:
                    result = subprocess.run(tokens, capture_output=True, text=True)
                    print(result.stdout, end="")
                except:
                    print("command not found")

if __name__ == "__main__":
    print("Simulated OS Shell with Piping & Security")
    print("Commands:")
    print("memory FIFO 3 | memory LRU 3")
    print("round-robin [quantum]")
    print("priority")
    print("jobs")
    print("Piping: ls | grep txt")
    shell_loop()