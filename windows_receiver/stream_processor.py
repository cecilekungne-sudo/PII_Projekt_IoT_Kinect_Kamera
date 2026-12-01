
import queue
import threading
from concurrent import futures

import cv2
import numpy as np
import grpc

from google.protobuf.empty_pb2 import Empty
from communication import image_interface_pb2
from communication import image_interface_pb2_grpc


PORT = 4321

# Es wird immer nur das neueste Bild gespeichert.
frame_queue = queue.Queue(maxsize=1)
queue_lock = threading.Lock()


class ImageReceiver(image_interface_pb2_grpc.ImageRecieverServicer):

    def __init__(self):
        self.received_count = 0

    def SayHello(self, request, context):
        return image_interface_pb2.HelloReply(
            message=f"Hello, {request.name}!"
        )

    def SendImage(self, request, context):

        try:
            rgb = np.frombuffer(request.rgb_img, dtype=np.uint8)
            depth = np.frombuffer(request.depth_img, dtype=np.uint16)

            if rgb.size != request.rgb_height * request.rgb_width * 3:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    "Ungueltige RGB-Bilddaten"
                )

            if depth.size != request.depth_height * request.depth_width:
                context.abort(
                    grpc.StatusCode.INVALID_ARGUMENT,
                    "Ungueltige Depth-Bilddaten"
                )

            rgb = rgb.reshape(
                (request.rgb_height, request.rgb_width, 3)
            )

            depth = depth.reshape(
                (request.depth_height, request.depth_width)
            )

            rgb = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)

            # Alte Bilder entfernen, damit nur das neueste angezeigt wird.
            with queue_lock:
                try:
                    while True:
                        frame_queue.get_nowait()
                except queue.Empty:
                    pass

                frame_queue.put_nowait((depth, rgb))

            self.received_count += 1

            if self.received_count % 30 == 0:
                print(
                    f"{self.received_count} Bildpaare empfangen",
                    flush=True
                )

            return Empty()

        except (ValueError, cv2.error) as error:
            context.abort(
                grpc.StatusCode.INVALID_ARGUMENT,
                str(error)
            )


def main():

    executor = futures.ThreadPoolExecutor(max_workers=4)
    server = grpc.server(executor)

    image_interface_pb2_grpc.add_ImageRecieverServicer_to_server(
        ImageReceiver(),
        server
    )

    port = server.add_insecure_port(f"0.0.0.0:{PORT}")

    if port == 0:
        raise RuntimeError("Port 4321 konnte nicht geöffnet werden.")

    cv2.namedWindow("Video", cv2.WINDOW_NORMAL)
    cv2.namedWindow("Depth", cv2.WINDOW_NORMAL)

    server.start()

    print("Server startet auf Port 4321")
    print("Beenden mit STRG+C oder Taste Q.")

    try:
        while True:

            frame = None

            with queue_lock:
                try:
                    frame = frame_queue.get_nowait()
                except queue.Empty:
                    pass

            if frame is not None:

                depth, rgb = frame

                depth_display = np.clip(
                    depth.astype(np.uint32) // 8,
                    0,
                    255
                ).astype(np.uint8)

                cv2.imshow("Video", rgb)
                cv2.imshow("Depth", depth_display)

            # OpenCV-Fenster regelmäßig aktualisieren.
            key = cv2.waitKey(1) & 0xFF

            if key == ord("q") or key == 27:
                print("Beenden durch Tastendruck.")
                break

    except KeyboardInterrupt:
        print("\nWindows-Empfänger wird beendet.")

    finally:
        print("Stoppe gRPC-Server ...")

        server.stop(grace=1).wait(timeout=3)

        cv2.destroyAllWindows()

        executor.shutdown(wait=True)

        print("Empfänger vollständig beendet.")


if __name__ == "__main__":
    main()
