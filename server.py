import http.server
import socketserver
import json
import os
import time
import threading

PORT = int(os.environ.get("PORT", 8080))

# Stato condiviso del circuito elettronico
circuit_state = {
    "switch": False,       # True = Chiuso (ON), False = Aperto (OFF)
    "vcc": 5.0,           # Tensione di alimentazione (Volt)
    "vf": 2.0,            # Tensione di soglia LED (Volt)
    "r_ohm": 150,         # Resistenza di limitazione (Ohm)
    "current_ma": 20.0,   # Corrente I = (Vcc - Vf) / R = 20mA
    "last_updated": time.time()
}

lock = threading.Lock()
listeners = []

class LEDCircuitHandler(http.server.SimpleHTTPRequestHandler):

    def log_message(self, format, *args):
        # Silenzia i log HTTP di routine per non intasare la console su Render
        return

    def do_OPTIONS(self):
        self.send_response(200)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')
        self.end_headers()

    def do_GET(self):
        if self.path == '/events':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            
            with lock:
                listeners.append(self.wfile)
                try:
                    payload = json.dumps({"type": "sync", "state": circuit_state}).encode('utf-8')
                    self.wfile.write(b"data: " + payload + b"\n\n")
                    self.wfile.flush()
                except Exception:
                    if self.wfile in listeners:
                        listeners.remove(self.wfile)
                    return

            try:
                while True:
                    time.sleep(15)
                    with lock:
                        ping = b": keepalive\n\n"
                        self.wfile.write(ping)
                        self.wfile.flush()
            except Exception:
                with lock:
                    if self.wfile in listeners:
                        listeners.remove(self.wfile)
                return

        elif self.path == '/api/state':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            with lock:
                body = json.dumps(circuit_state).encode('utf-8')
            self.wfile.write(body)
            return

        return super().do_GET()

    def do_POST(self):
        global circuit_state, listeners
        if self.path in ('/api/update', '/api/toggle'):
            content_length = int(self.headers.get('Content-Length', 0))
            post_data = self.rfile.read(content_length)
            
            with lock:
                try:
                    data = json.loads(post_data.decode('utf-8'))
                    if 'switch' in data:
                        circuit_state['switch'] = bool(data['switch'])
                    elif data.get('action') == 'toggle':
                        circuit_state['switch'] = not circuit_state['switch']
                    
                    circuit_state['last_updated'] = time.time()
                except Exception as e:
                    pass

                payload = json.dumps({"type": "update", "state": circuit_state}).encode('utf-8')
                broadcast_bytes = b"data: " + payload + b"\n\n"
                
                dead = []
                for w in listeners:
                    try:
                        w.write(broadcast_bytes)
                        w.flush()
                    except Exception:
                        dead.append(w)
                for d in dead:
                    if d in listeners:
                        listeners.remove(d)

            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Access-Control-Allow-Origin', '*')
            self.end_headers()
            
            with lock:
                resp = json.dumps({"status": "ok", "state": circuit_state}).encode('utf-8')
            self.wfile.write(resp)
            return


class ThreadingTCPServer(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True
    allow_reuse_address = True

if __name__ == '__main__':
    print("=" * 60)
    print("   CIRCUITO LED INTERATTIVO REAL-TIME - RENDER CLOUD SERVER")
    print("=" * 60)
    print(f" Avvio sulla porta: {PORT}")
    print("=" * 60)

    with ThreadingTCPServer(("0.0.0.0", PORT), LEDCircuitHandler) as httpd:
        try:
            httpd.serve_forever()
        except KeyboardInterrupt:
            print("\nServer arrestato.")
