
import time
import cv2
import numpy as np
import grpc

from datetime import datetime, timezone
from google.protobuf.timestamp_pb2 import Timestamp

from communication import image_interface_pb2
from communication import image_interface_pb2_grpc


# Video-Datei
VIDEO_PATH = r"D:\MA_Kurs\PII_Projekt\PII-IoT-Kinect\test_video.mp4"

# Lokaler gRPC-Empfänger
SERVER_ADDRESS = "127.0.0.1:4321"

# Übertragungsrate
FPS = 20

# Bildgröße
WIDTH = 640
HEIGHT = 480


def main():

    print("Öffne MP4-Video ...")

    cap = cv2.VideoCapture(VIDEO_PATH)

    if not cap.isOpened():
        print("Fehler: Video konnte nicht geöffnet werden.")
        return

    print("Video erfolgreich geöffnet.")

    print("Verbinde mit lokalem gRPC-Empfänger ...")

    try:
        with grpc.insecure_channel(SERVER_ADDRESS) as channel:

            grpc.channel_ready_future(channel).result(timeout=10)

            stub = image_interface_pb2_grpc.ImageRecieverStub(channel)

            response = stub.SayHello(
                image_interface_pb2.HelloRequest(
                    name="Windows MP4 Sender"
                )
            )

            print("Empfänger:", response.message)

            print("MP4-Livestream gestartet. STRG+C zum Beenden.")

            frame_count = 0

            while True:

                ret, frame = cap.read()

                # Video erneut von vorne starten
                if not ret:
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue

                # Bildgröße reduzieren
                frame = cv2.resize(frame, (WIDTH, HEIGHT))

                # OpenCV liefert BGR, wir senden RGB
                rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

                # Simuliertes Depth-Bild erzeugen
                gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

                depth = (
                    500 + gray.astype(np.uint16) * 5
                ).astype(np.uint16)

                # Zeitstempel
                ts = Timestamp()
                ts.FromDatetime(datetime.now(timezone.utc))

                # gRPC-Nachricht erstellen
                message = image_interface_pb2.KinectImage(
                    ts=ts,
                    rgb_img=np.ascontiguousarray(rgb).tobytes(),
                    rgb_height=HEIGHT,
                    rgb_width=WIDTH,
                    depth_img=np.ascontiguousarray(depth).tobytes(),
                    depth_height=HEIGHT,
                    depth_width=WIDTH
                )

                # Bilder senden
                stub.SendImage(message, timeout=5)

                frame_count += 1

                if frame_count % 10 == 0:
                    print(f"{frame_count} Bilder gesendet")

                time.sleep(1 / FPS)

    except KeyboardInterrupt:
        print("\nVideo-Sender wird beendet.")

    except grpc.RpcError as error:
        print("gRPC-Fehler:", error)

    finally:
        cap.release()
        print("Video-Datei geschlossen.")


if __name__ == "__main__":
    main()
