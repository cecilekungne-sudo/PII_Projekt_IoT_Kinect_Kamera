
import time
import threading
import signal

import numpy as np
import cv2
import freenect
import frame_convert2
import grpc

from datetime import datetime, timezone
from google.protobuf.timestamp_pb2 import Timestamp

import image_interface_pb2
import image_interface_pb2_grpc


# --------------------------------------------------
# KONFIGURATION
# --------------------------------------------------

SERVER_ADDRESS = "141.19.149.138:4321"
FPS = 10


# --------------------------------------------------
# GLOBALE VARIABLEN
# --------------------------------------------------

latest_rgb = None
latest_depth = None

frame_lock = threading.Lock()
stop_event = threading.Event()

rgb_count = 0
depth_count = 0


# --------------------------------------------------
# RGB CALLBACK
# --------------------------------------------------

def video_callback(dev, data, timestamp):

    global latest_rgb, rgb_count

    image = frame_convert2.video_cv(data)

    success, encoded = cv2.imencode(".jpg", image)

    if success:

        rgb_data = np.ascontiguousarray(data).copy()

        with frame_lock:
            latest_rgb = rgb_data
            rgb_count += 1


# --------------------------------------------------
# DEPTH CALLBACK
# --------------------------------------------------

def depth_callback(dev, data, timestamp):

    global latest_depth, depth_count

    image = frame_convert2.pretty_depth_cv(data)

    success, encoded = cv2.imencode(".jpg", image)

    if success:

        depth_data = np.ascontiguousarray(data).copy()

        with frame_lock:
            latest_depth = depth_data
            depth_count += 1


# --------------------------------------------------
# GRACEFUL SHUTDOWN
# --------------------------------------------------

def handle_sigint(signum, frame):

    print("\nSTRG+C erkannt. Kinect wird beendet...")
    stop_event.set()


def runloop_body(dev, ctx):

    if stop_event.is_set():
        raise freenect.Kill()


# --------------------------------------------------
# GRPC SENDER
# --------------------------------------------------

def send_images(stub):

    last_status_time = time.time()

    while not stop_event.is_set():

        with frame_lock:
            rgb = None if latest_rgb is None else latest_rgb.copy()
            depth = None if latest_depth is None else latest_depth.copy()

            current_rgb_count = rgb_count
            current_depth_count = depth_count

        if rgb is not None and depth is not None:

            try:

                timestamp = Timestamp()
                timestamp.GetCurrentTime()

                message = image_interface_pb2.KinectImage(
                    ts=timestamp,
                    rgb_img=rgb.tobytes(),
                    rgb_height=rgb.shape[0],
                    rgb_width=rgb.shape[1],
                    depth_img=depth.astype(np.uint16).tobytes(),
                    depth_height=depth.shape[0],
                    depth_width=depth.shape[1]
                )

                stub.SendImage(message, timeout=5)

                print(
                    f"Gesendet: RGB {rgb.shape} | "
                    f"Depth {depth.shape}"
                )

            except grpc.RpcError as error:

                print("gRPC Fehler:", error)

        if time.time() - last_status_time >= 10:

            print(
                f"Erfassung: RGB={current_rgb_count}, "
                f"Depth={current_depth_count}"
            )

            last_status_time = time.time()

        time.sleep(1 / FPS)

    print("gRPC-Sender beendet.")


# --------------------------------------------------
# MAIN
# --------------------------------------------------

def main():

    signal.signal(signal.SIGINT, handle_sigint)

    print(f"Verbinde mit Windows: {SERVER_ADDRESS}")

    channel = grpc.insecure_channel(SERVER_ADDRESS)

    try:

        grpc.channel_ready_future(channel).result(timeout=10)

        stub = image_interface_pb2_grpc.ImageRecieverStub(channel)

        response = stub.SayHello(
            image_interface_pb2.HelloRequest(
                name="Raspberry Pi 4 - Kinect V2"
            ),
            timeout=5
        )

        print("Windows-Empfänger:", response.message)

        sender_thread = threading.Thread(
            target=send_images,
            args=(stub,),
            daemon=True
        )

        sender_thread.start()

        print("RGB + Depth Livestream gestartet.")
        print("Abbruch mit STRG+C.")

        freenect.runloop(
            video=video_callback,
            depth=depth_callback,
            body=runloop_body
        )

    except grpc.RpcError as error:

        print("gRPC-Verbindungsfehler:", error)

    except Exception as error:

        print("Fehler:", error)

    finally:

        stop_event.set()

        if "sender_thread" in locals():
            sender_thread.join(timeout=6)

        channel.close()

        print("Sender beendet.")


# --------------------------------------------------
# PROGRAMMSTART
# --------------------------------------------------

if __name__ == "__main__":
    main()

