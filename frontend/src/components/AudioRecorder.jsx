import { useState, useEffect } from 'react';
import { useAudioRecorder } from '../hooks/useAudioRecorder';
import { api } from '../services/api';
import Icon from './Icon';

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, '0');
  return `${minutes}:${(seconds % 60).toString().padStart(2, '0')}`;
}

/** Record speech, turn it into catalogue items. onItems(items) returns a short summary to show. */
export default function AudioRecorder({ onItems, onProcessingChange, disabled }) {
  const { isRecording, startRecording, stopRecording } = useAudioRecorder();
  const [isStarting, setIsStarting] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [feedback, setFeedback] = useState(null);
  const visibleFeedback = feedback;

  useEffect(() => {
    if (!isRecording) return;
    const timer = setInterval(() => setElapsed((previous) => previous + 1), 1000);
    return () => clearInterval(timer);
  }, [isRecording]);

  async function handleStart() {
    setIsStarting(true);
    setFeedback(null);
    setElapsed(0);
    try {
      await startRecording();
    } catch {
      setFeedback({ error: true, message: 'Microphone unavailable. Check browser permissions, or scan and search instead.' });
    } finally {
      setIsStarting(false);
    }
  }

  async function handleTranscribe() {
    setIsProcessing(true);
    onProcessingChange(true);
    setFeedback(null);
    try {
      const audioBlob = await stopRecording();
      if (!audioBlob?.size) {
        setFeedback({ error: true, message: 'This recording is empty. Record the items again.' });
        return;
      }
      const { items, transcript } = await api.transcribe(audioBlob);
      if (!items?.length) {
        setFeedback({ error: true, message: 'No products were picked up. Say the product names and quantities again.', transcript });
        return;
      }
      const summary = await onItems(items);
      setFeedback({ error: summary.error, message: summary.message, transcript });
    } catch (error) {
      setFeedback({ error: true, message: error.message || 'Could not process this recording. Try again, or scan and search instead.' });
    } finally {
      setIsProcessing(false);
      onProcessingChange(false);
    }
  }

  return (
    <details className="voice-card">
      <summary className="voice-toggle">
        <span className="voice-toggle-icon"><Icon name="mic" size={18} /></span>
        <span>Voice entry</span>
        {isRecording && !isProcessing && <span className="voice-collapsed-status recording-time">Recording</span>}
        {isProcessing && <span className="voice-collapsed-status">Processing…</span>}
        <Icon name="chevron" size={18} />
      </summary>
      <div className="voice-content">
        <p className="voice-example">Try “Two Amul butter, half kilo sugar and one Tata salt.”</p>

        <div className="recording-actions">
          <button type="button" className="voice-button" onClick={isRecording ? handleTranscribe : handleStart} disabled={disabled || isStarting || isProcessing}>
            {isProcessing ? <span className="spinner" aria-hidden="true" /> : <Icon name={isRecording ? 'plus' : 'mic'} size={18} />}
            {isProcessing ? 'Processing…' : isRecording ? 'Add to bill' : isStarting ? 'Opening microphone…' : 'Record items'}
          </button>
          {isRecording && !isProcessing && <span className="recording-time">Recording {formatTime(elapsed)}</span>}
        </div>
        {visibleFeedback && (
          <div className={`voice-feedback${visibleFeedback.error ? ' feedback-error' : ''}`} role={visibleFeedback.error ? 'alert' : 'status'}>
            {!visibleFeedback.error && <Icon name="check" size={17} />}
            <div>
              <strong>{visibleFeedback.message}</strong>
              {visibleFeedback.transcript && <p>“{visibleFeedback.transcript}”</p>}
            </div>
          </div>
        )}
      </div>
    </details>
  );
}
