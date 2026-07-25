import socket
import sys
import threading
import time
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes, serialization

response_received = threading.Event()
response_received.set()


last_command = None
last_filename = None
connected = False

def parse_messages(buffer):
    indices = []
    i = 0
    while i < len(buffer):
        if buffer[i:i+5] == "200\n\n":
            indices.append((i, "200"))
            i += 5
        elif buffer[i:i+5] == "500\n\n":
            indices.append((i, "500"))
            i += 5
        else:
            i += 1
            
    if not indices:
        return [], buffer
        
    messages = []
    for idx in range(len(indices)):
        start_pos, status = indices[idx]
        if idx + 1 < len(indices):
            end_pos = indices[idx + 1][0]
            content = buffer[start_pos + 5 : end_pos]
        else:
            content = buffer[start_pos + 5 :]
            lines = content.strip('\n').split('\n')
            first_line = lines[0].strip() if lines else ""
            if first_line in ("Broadcast", "Private"):
                if len(lines) < 3:
                    return messages, buffer[start_pos:]
            elif first_line in ("join", "quit"):
                if len(lines) < 2:
                    return messages, buffer[start_pos:]
                    
        messages.append((status, content))
        
    return messages, ""

def data_listener(data_socket):
    global last_command, connected, last_filename
    buffer = ""
    try:
        while connected:
            data = data_socket.recv(4096)
            if not data:
                break
            
            buffer += data.decode('utf-8')
            messages, buffer = parse_messages(buffer)
            
            for status, content in messages:
                lines = content.strip('\n').split('\n')
                first_line = lines[0].strip() if lines else ""
                
                if status == "500":
                    print("500 status code received.")
                    if last_command is not None:
                        last_command = None
                        response_received.set()
                    continue
                
                # process 200 statuses
                if first_line == "Broadcast":
                    sender = lines[1]
                    msg = lines[2]
                    print("200 status code received.")
                    print(f"Broadcast message from {sender}: {msg}")
                    
                    if last_command == "broadcast":
                        last_command = None
                        response_received.set()
                        
                elif first_line == "Private":
                    sender = lines[1]
                    msg = lines[2]
                    print("200 status code received.")
                    print(f"{sender}: {msg}")
                    
                elif first_line in ("join", "quit"):
                    pass
                    
                else:
                    if last_command == "login":
                        print("200 status code received. Login successful")
                        last_command = None
                        response_received.set()
                    elif last_command == "who":
                        print(f"200 status code received. Users currently connected: {content.strip()}")
                        last_command = None
                        response_received.set()
#------------------------------------list-----------------------------------------
                    elif last_command == "list":
                        print(f"200 status code received. Files: {content.strip()}")
                        last_command = None
                        response_received.set()
#--------------------------------------------------------------------------------                
#--------------------------------delete------------------------------------------
                    elif last_command == "dele":
                        print("200 status code received. file deleted")
                        last_command = None
                        response_received.set()
#--------------------------------------------------------------------------------



#--------------------------------retrieve---------------------------------------
                    elif last_command == "retr":
                        with open(last_filename, "wb") as f:
                            f.write(content.encode("utf-8"))
                        print(f"200 status code received. file retrieved as {last_filename}")
                        last_command = None
                        last_filename= None
                        response_received.set()
#-------------------------------------------------------------------------------


#-------------------------------------------------------------------------------
                    elif last_command == "stor":
                        print("200 status code received. File sent.")
                        last_command = None
                        response_received.set()


#-------------------------------------------------------------------------------
                        
                    elif last_command == "private":
                        print("200 status code received. Message sent.")
                        last_command = None
                        response_received.set()
                    elif last_command == "quit":
                        print("200 status code received.")
                        last_command = None
                        response_received.set()
                    else:
                        print("200 status code received.")
                        
    except Exception as e:
        print("CLIENT ERROR:", e)
    finally:
        connected = False
        data_socket.close()

def main():
    global last_command, connected, last_filename
    print("Starting client...")
    
    control_socket = None
    data_socket = None
    server_ip = None

    try:
        while True:
            response_received.wait()
            time.sleep(0.05)
            
            try:
                cmd_input = input("> ").strip()
            except (EOFError, KeyboardInterrupt):
                break
                
            if not cmd_input:
                continue

            parts = cmd_input.split(' ')
            cmd = parts[0]

            if cmd == "connect":
                if connected:
                    print("Already connected.")
                    continue
                if len(parts) < 3:
                    print("Usage: connect <ip> <port>")
                    continue
                
                server_ip = parts[1]
                try:
                    control_port = int(parts[2])
                except ValueError:
                    print("Invalid port.")
                    continue

                try:
                    control_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    control_socket.connect((server_ip, control_port))
                    
                    # send connect details
                    control_socket.sendall(cmd_input.encode('utf-8'))
                    
                    # block and wait for response on control socket
                    resp_data = control_socket.recv(1024).decode('utf-8').strip()
                    resp_parts = resp_data.split('\n\n', 1)
                    
                    if len(resp_parts) < 2 or resp_parts[0].strip() != "200":
                        print("500 status code received.")
                        control_socket.close()
                        control_socket = None
                        continue
                        
                    data_port = int(resp_parts[1].strip())
                    print(f"200 status code received. Starting data connection on port {data_port}")
                    
                    # connect the secondary data socket
                    data_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                    data_socket.connect((server_ip, data_port))
                    connected = True
                    
                    # start the background listener
                    t = threading.Thread(target=data_listener, args=(data_socket,))
                    t.daemon = True
                    t.start()
                    
                except Exception:
                    print("500 status code received.")
                    if control_socket:
                        control_socket.close()
                        control_socket = None
                    if data_socket:
                        data_socket.close()
                        data_socket = None
                    connected = False

            elif cmd in ("login", "who", "broadcast", "private", "list", "retr", "stor", "dele", "quit"):
                if not connected:
                    print("Not connected. Use 'connect <ip> <port>' first.")
                    continue
                
                if cmd == "quit":
                    last_command = "quit"
                    response_received.clear()
                    try:
                        control_socket.sendall(b"quit")
                    except Exception:
                        response_received.set()
                    
                    response_received.wait()
                    break
                
                if cmd == "retr":
                    if len(parts) < 2:
                        print("Usage: retr <filename>")
                        continue
                    last_filename = parts[1].strip()

                elif cmd == "stor":
                    if len(parts) < 2:
                        print("Usage: stor <filename>")
                        continue
                    filename = parts[1].strip()
                    try:
                        with open(filename, "rb") as f:
                            file_data = f.read()
                    except FileNotFoundError:
                        print("File not found on client.")
                        continue
                    last_command = "stor"
                    response_received.clear()
                    try:
                        control_socket.sendall(cmd_input.encode("utf-8"))
                        time.sleep(0.2)
                        data_socket.sendall(file_data)
                    except Exception as e:
                        print("Connection lost.", e)
                        response_received.set()
                        connected = False
                    continue
                last_command = cmd
                response_received.clear()
                try:
                    control_socket.sendall(cmd_input.encode("utf-8"))
                    
                except Exception:
                    print("Connection lost.")
                    response_received.set()
                    connected = False
                    
            else:
                print("Unknown command.")
                
    except KeyboardInterrupt:
        pass
    finally:
        connected = False
        if control_socket:
            control_socket.close()
        if data_socket:
            data_socket.close()

if __name__ == "__main__":
    main()
