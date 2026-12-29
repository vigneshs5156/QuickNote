import { useState, useRef, useCallback } from 'react';

/** Manage recording and return the completed audio when stopped. */
export function useAudioRecorder() {
  const [isRecording, setIsRecording] = useState(false);
  const mediaRecorderRef = useRef(null);
  const recordingRef = useRef(null);

  const startRecording = useCallback(async () => {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    try {
      const mediaRecorder = new MediaRecorder(stream);
      mediaRecorderRef.current = mediaRecorder;
      const chunks = [];

      mediaRecorder.ondataavailable = (event) => {
        if (event.data.size > 0) {
          chunks.push(event.data);
        }
      };

      recordingRef.current = new Promise((resolve) => {
        mediaRecorder.onstop = () => {
          const blob = new Blob(chunks, { type: mediaRecorder.mimeType || 'audio/webm' });
          stream.getTracks().forEach((track) => track.stop());
          setIsRecording(false);
          resolve(blob);
        };
        mediaRecorder.onerror = () => {
          stream.getTracks().forEach((track) => track.stop());
          setIsRecording(false);
          resolve(null);
        };
      });

      mediaRecorder.start();
      setIsRecording(true);
    } catch (error) {
      stream.getTracks().forEach((track) => track.stop());
      mediaRecorderRef.current = null;
      recordingRef.current = null;
      throw error;
    }
  }, []);

  const stopRecording = useCallback(async () => {
    if (mediaRecorderRef.current?.state === 'recording') {
      mediaRecorderRef.current.stop();
    }
    const blob = await recordingRef.current;
    recordingRef.current = null;
    mediaRecorderRef.current = null;
    return blob;
  }, []);

  return { isRecording, startRecording, stopRecording };
}
