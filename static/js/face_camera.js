(() => {
  'use strict';
  const video = document.getElementById('faceVideo');
  const canvas = document.getElementById('faceCanvas');
  const form = document.getElementById('faceForm');
  const input = document.getElementById('face_image');
  const status = document.getElementById('cameraStatus');
  const startButton = document.getElementById('startCamera');
  const captureButton = document.getElementById('captureFace');
  const stopButton = document.getElementById('stopCamera');
  if (!video || !canvas || !form || !input) return;

  let stream = null;
  const say = (message) => { if (status) status.textContent = message; };
  const stopCamera = () => {
    if (stream) stream.getTracks().forEach((track) => track.stop());
    stream = null;
    video.srcObject = null;
    if (captureButton) captureButton.disabled = true;
    if (stopButton) stopButton.disabled = true;
    if (startButton) startButton.disabled = false;
  };

  startButton?.addEventListener('click', async () => {
    if (!navigator.mediaDevices?.getUserMedia) {
      say('Camera API unavailable. Use HTTPS or localhost, or upload an image instead.');
      return;
    }
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } }
      });
      video.srcObject = stream;
      await video.play();
      captureButton.disabled = false;
      stopButton.disabled = false;
      startButton.disabled = true;
      say('Camera ready. Keep only your face in the frame and capture when clear.');
    } catch (error) {
      stopCamera();
      say(error?.name === 'NotAllowedError'
        ? 'Camera permission was denied. Allow camera access or upload an image.'
        : 'Could not start the camera. Check that it is connected and not in use, or upload an image.');
    }
  });

  captureButton?.addEventListener('click', () => {
    if (!stream || video.videoWidth < 64 || video.videoHeight < 64) {
      say('Camera frame is not ready. Wait a moment and try again.');
      return;
    }
    const scale = Math.min(1, 1280 / video.videoWidth);
    canvas.width = Math.round(video.videoWidth * scale);
    canvas.height = Math.round(video.videoHeight * scale);
    const context = canvas.getContext('2d', { alpha: false });
    context.drawImage(video, 0, 0, canvas.width, canvas.height);
    canvas.toBlob((blob) => {
      if (!blob) { say('Could not capture the image. Please retry.'); return; }
      const captured = new File([blob], 'attendai-camera-capture.jpg', { type: 'image/jpeg' });
      try {
        const transfer = new DataTransfer();
        transfer.items.add(captured);
        input.files = transfer.files;
        say('Face captured. Submit the form to verify it.');
      } catch (_) {
        say('Capture could not be attached to the form in this browser. Please use image upload.');
      }
      stopCamera();
    }, 'image/jpeg', 0.88);
  });

  stopButton?.addEventListener('click', () => { stopCamera(); say('Camera stopped.'); });
  input.addEventListener('change', () => {
    if (input.files?.length) say('Image selected. Submit the form to continue.');
  });
  form.addEventListener('submit', (event) => {
    if (!input.files?.length) {
      event.preventDefault();
      say('Capture a face with the camera or choose an image before submitting.');
      return;
    }
    stopCamera();
  });
  window.addEventListener('pagehide', stopCamera);
})();
