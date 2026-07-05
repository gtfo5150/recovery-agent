# Mac mini server — Python 3, no installs required

Two small servers that run on macOS with the built-in `python3`. Nothing to
`pip install`. Both stay on your own machine/network — they never connect to
any outside server, and nothing outside your router can reach them.

| File | What it does | Default address |
|---|---|---|
| `build_server.py` | Builds **C++** projects and tests **Python 3** projects from a browser dashboard | http://127.0.0.1:8010/ |
| `server.py` | Shares one folder (browse / download / upload) with devices on your Wi-Fi | http://127.0.0.1:8000/ |

## One-time Mac setup

1. Install Apple's compiler tools (gives you `clang++`, `make`, `cmake` via
   Homebrew if you want it):

   ```bash
   xcode-select --install
   ```

2. Copy this `mac_server` folder to your Mac (e.g. clone this repo, or
   AirDrop the two `.py` files).

## Build server (C++ and Python 3)

```bash
mkdir -p ~/Projects            # each subfolder = one project
python3 build_server.py ~/Projects
```

Open <http://127.0.0.1:8010/>. Every folder inside `~/Projects` shows up with
a **Build** button:

- **C++** — auto-detects the right way to build:
  - `CMakeLists.txt` → `cmake -S . -B build && cmake --build build`
  - `Makefile` → `make`
  - otherwise → `clang++ -std=c++17 -Wall *.cpp -o build/<project>`
- **Python 3** — syntax-checks every `.py` file, then runs
  `python3 -m unittest discover -s tests` if the project has a `tests/`
  folder.

The build log streams to the browser and the page refreshes itself until the
build finishes. Builds only run on folders already on your Mac — nothing can
be uploaded to or executed on this server from elsewhere.

### Try it in 30 seconds

```bash
mkdir -p ~/Projects/hello
cat > ~/Projects/hello/main.cpp <<'EOF'
#include <iostream>
int main() { std::cout << "hello from the build server\n"; }
EOF
python3 build_server.py ~/Projects
# open http://127.0.0.1:8010/ and click Build
~/Projects/hello/build/hello     # run the compiled binary
```

## File server

```bash
python3 server.py ~/Public --lan --password pick-a-secret
```

- Without `--lan` it is reachable from this Mac only.
- With `--lan` the startup banner prints the address other devices on your
  Wi-Fi can open (e.g. `http://192.168.1.20:8000/`).
- `--password` makes every device type the password first. Uploads never
  overwrite an existing file.

## Keeping a server running after you log out

```bash
# run in the background and survive closing the terminal window
nohup python3 build_server.py ~/Projects >> ~/build_server.log 2>&1 &
```

To stop it: `pkill -f build_server.py`.

## Scope and safety

- Both servers bind to `127.0.0.1` unless you explicitly pass `--lan`;
  `--lan` still only reaches your local network, never the internet.
- macOS will show one firewall prompt ("allow python3 to accept incoming
  connections?") the first time you use `--lan` — click Allow.
- These are home/LAN tools. Don't port-forward them on your router.
