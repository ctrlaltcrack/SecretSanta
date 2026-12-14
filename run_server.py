"""
Starts the Secret Santa web server bound to 0.0.0.0 so you can use it
both on your laptop/desktop AND on any mobile phone connected to the same Wi-Fi!
"""
import socket
import uvicorn


def get_lan_ip() -> str:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except Exception:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    port = 8000
    lan_ip = get_lan_ip()
    print("=" * 68)
    print(" 🎁 Salem Fellowship Youth Secret Santa — Mobile & Desktop Server")
    print("=" * 68)
    print(f" 💻 On this computer : http://127.0.0.1:{port}")
    print(f" 📱 On your mobile   : http://{lan_ip}:{port}  (same Wi-Fi)")
    print("=" * 68)
    uvicorn.run("app.main:app", host="0.0.0.0", port=port, reload=True)
