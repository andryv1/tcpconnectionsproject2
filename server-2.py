import socket
import sys
import threading
import os
from cryptography.hazmat.primitives.asymmetric import rsa, padding
from cryptography.hazmat.primitives import hashes, serialization

clients = {}
clients_lock = threading.Lock()
server_private_key = None
server_public_key = None
server_public_bytes = None

# send a message to everyone logged in
def broadcast_message(sender, msg):
    response = f"200\n\nBroadcast\n{sender}\n{msg}"
    with clients_lock:
        for username, conns in list(clients.items()):
            try:
                conns['data'].sendall(response.encode('utf-8'))
            except:
                pass

# send join/quit alert to everyone else
def broadcast_notification(notif_type, username):
    response = f"200\n\n{notif_type}\n{username}"
    with clients_lock:
        for user, conns in list(clients.items()):
            if user != username:
                try:
                    conns['data'].sendall(response.encode('utf-8'))
                except:
                    pass

def handle_client(control_conn, addr):
    username = None
    data_conn = None
    try:
        # wait for connect command first
        data = control_conn.recv(1024).decode('utf-8').strip()
        if not data.startswith("connect"):
            control_conn.sendall(b"500\n\nExpected connect command")
            control_conn.close()
            return

        print("Connection requested. Creating data socket")
        
        # open a new data socket on an available port
        data_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        data_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        data_socket.bind(('', 0))
        data_port = data_socket.getsockname()[1]
        data_socket.listen(1)

        # send data port back to client control connection
        response = f"200\n\n{data_port}\n\n".encode("utf-8") + server_public_bytes
        control_conn.sendall(response)

        # accept connection on the new data port
        data_conn, data_addr = data_socket.accept()
        data_socket.close()

        # command loop
        while True:
            cmd_data = control_conn.recv(1024)
            if not cmd_data:
                break
            
            command_str = cmd_data.decode('utf-8').strip()
            if not command_str:
                continue

            parts = command_str.split(' ', 1)
            cmd = parts[0]

            if cmd == "login":
                if len(parts) < 2:
                    data_conn.sendall(b"500\n\nMissing username")
                    continue
                req_username = parts[1].strip()
                print(f"Login requested by: {req_username}")
                
                with clients_lock:
                    taken = req_username in clients

                if taken:
                    data_conn.sendall(b"500\n\nUsername already taken")
                else:
                    username = req_username
                    with clients_lock:
                        clients[username] = {
                            'control': control_conn,
                            'data': data_conn
                        }
                    # success response
                    data_conn.sendall(b"200\n\n")
                    # alert others
                    broadcast_notification("join", username)
#----------------------------list function----------------------------------
            elif cmd == "list":
                print(f"List requested by {username}. Sending files.")
                files = os.listdir(".")
                response = "200\n\n" + ", ".join(files)
                data_conn.sendall(response.encode("utf-8"))
#---------------------------------------------------------------------------

#----------------------------delete function--------------------------------
            elif cmd == "dele":
                if len(parts) < 2:
                    data_conn.sendall(b"500\n\nMissing filename")
                    continue

                filename = parts[1].strip()

                try:
                    print(f"Dele requested by {username}. Deleting file: {filename}")
                    os.remove(filename)
                    print("Delete complete")
                    data_conn.sendall(b"200\n\n")

                except FileNotFoundError:
                    data_conn.sendall(b"500\n\nFile not found")
#--------------------------------------------------------------------------


#----------------------------retrieve function------------------------------
#client ask -> server get request -> server open file -> server copy info -> server sends info -> client gets info -> rebuild file 


            elif cmd == "retr":
                if len(parts) < 2:
                    data_conn.sendall(b"500\n\nMissing filename")
                    continue
                filename = parts[1].strip()
                
                try:
                    print(f"Retr requested by {username}. Sending file: {filename}")
                    with open(filename, "rb") as f: # you open the file and read it 
                        file_data = f.read()        # you store the read data in file_data
                    response = b"200\n\n" + file_data  
                    data_conn.sendall(response) #we give back variable response
                    print("File sent.")
                except FileNotFoundError:
                    data_conn.sendall(b"500\n\nFile not found")
#---------------------------------------------------------------------------
#--------------------------------------------------------------------------
            elif cmd == "stor":
                filename = parts[1].strip()
                data_conn.sendall(b"200\n\n")

                file_data = data_conn.recv(4096)
                with open(filename, "wb") as f:
                        f.write(file_data)
                print("STOR complete")
#----------------------------------------------------------------------------

            elif cmd == "who":
                print("Who requested. Sending users.")
                with clients_lock:
                    user_list = ", ".join(clients.keys())
                response = f"200\n\n{user_list}"
                data_conn.sendall(response.encode('utf-8'))

            elif cmd == "broadcast":
                if not username:
                    data_conn.sendall(b"500\n\nMust be logged in")
                    continue
                if len(parts) < 2:
                    data_conn.sendall(b"500\n\nMissing message")
                    continue
                msg = parts[1]
                print(f"Broadcast requested by {username}")
                print(f"Message: {msg}")
                broadcast_message(username, msg)

            elif cmd == "private":
                if not username:
                    data_conn.sendall(b"500\n\nMust be logged in")
                    continue
                if len(parts) < 2:
                    data_conn.sendall(b"500\n\nMissing parameters")
                    continue
                
                subparts = parts[1].split(' ', 1)
                if len(subparts) < 2:
                    data_conn.sendall(b"500\n\nMissing message")
                    continue
                
                target_user = subparts[0].strip()
                msg = subparts[1]
                
                print(f"Private message from {username} to {target_user}")

                recipient_conn = None
                with clients_lock:
                    if target_user in clients:
                        recipient_conn = clients[target_user]['data']

                if recipient_conn is None:
                    data_conn.sendall(b"500\n\nUser not found")
                else:
                    # deliver to recipient
                    recipient_response = f"200\n\nPrivate\n{username}\n{msg}"
                    recipient_conn.sendall(recipient_response.encode('utf-8'))
                    # confirm to sender
                    data_conn.sendall(b"200\n\n")

            elif cmd == "quit":
                if username:
                    print(f"Quit requested by {username}")
                else:
                    print("Quit requested")
                
                data_conn.sendall(b"200\n\n")
                break

            else:
                data_conn.sendall(b"500\n\nUnknown command")

    except Exception as e:
        pass
    finally:
        control_conn.close()
        if data_conn:
            data_conn.close()
        
        if username:
            with clients_lock:
                if username in clients:
                    del clients[username]
            broadcast_notification("quit", username)

def main():
    
    global server_private_key, server_public_key, server_public_bytes
    
    
    print("Starting server...")
    print("Creating server socket")
    print("Creating RSA keypair")

    server_private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048
    )
    server_public_key = server_private_key.public_key()
    print("RSA keypair created")


    server_public_bytes = server_public_key.public_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PublicFormat.SubjectPublicKeyInfo
    )
    
    
    
    
    if len(sys.argv) < 2:
        print("Usage: python server.py <port>")
        sys.exit(1)

    port = int(sys.argv[1])

    server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    
    try:
        server_socket.bind(('', port))
        server_socket.listen(10)
        print("Awaiting connections...")
    except Exception as e:
        print(f"Error starting server on port {port}: {e}")
        sys.exit(1)

    try:
        while True:
            conn, addr = server_socket.accept()
            t = threading.Thread(target=handle_client, args=(conn, addr))
            t.daemon = True
            t.start()
    except KeyboardInterrupt:
        print("\nShutting down server.")
    finally:
        server_socket.close()

if __name__ == "__main__":
    main()
