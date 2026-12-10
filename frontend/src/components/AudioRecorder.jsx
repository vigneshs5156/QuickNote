import { useState, useEffect } from 'react';
import { useAudioRecorder } from '../hooks/useAudioRecorder';
import { transcribeAudio } from '../services/api';
import Icon from './Icon';

function formatTime(seconds) {
  const minutes = Math.floor(seconds / 60).toString().padStart(2, '0');
  return `${minutes}:${(seconds % 60).toString().padStart(2, '0')}`;
}

export default function AudioRecorder({ onItems, onProcessingChange, disabled, submittedOrderId }) {
  const { isRecording, audioBlob, audioUrl, startRecording, stopRecording, resetRecording } = useAudioRecorder();
  const [isStarting, setIsStarting] = useState(false);
  const [isProcessing, setIsProcessing] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [feedback, setFeedback] = useState(null);
  const visibleFeedback = feedback && (feedback.error || feedback.submittedOrderId === submittedOrderId) ? feedback : null;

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
      setFeedback({ error: true, message: 'Microphone unavailable. Check your browser permissions or add items from the menu.' });
    } finally {
      setIsStarting(false);
    }
  }

  async function handleTranscribe() {
    if (!audioBlob?.size) {
      setFeedback({ error: true, message: 'This recording is empty. Discard it and record again.' });
      return;
    }
    setIsProcessing(true);
    onProcessingChange(true);
    setFeedback(null);
    try {
      const { items, transcript } = await transcribeAudio(audioBlob);
      if (!items?.length) {
        setFeedback({ error: true, message: 'No menu items were picked up. Try saying the item names and quantities again.', transcript });
        return;
      }
      onItems(items);
      resetRecording();
      setFeedback({ message: 'Items added to your order', transcript, submittedOrderId });
    } catch {
      setFeedback({ error: true, message: 'Could not process this recording. Try again or add items from the menu.' });
    } finally {
      setIsProcessing(false);
      onProcessingChange(false);
    }
  }

  function handleDiscard() {
    resetRecording();
    setFeedback(null);
  }

  return (
    <details className="voice-card">
      <summary className="voice-toggle">
        <span className="voice-toggle-icon"><Icon name="mic" size={18} /></span>
        <span>Voice order</span>
        {isRecording && <span className="voice-collapsed-status recording-time">Recording</span>}
        {isProcessing && <span className="voice-collapsed-status">Processing…</span>}
        {!isProcessing && audioUrl && <span className="voice-collapsed-status">Audio ready</span>}
        <Icon name="chevron" size={18} />
      </summary>
      <div className="voice-content">
        <p className="voice-example">Try “Two chicken burgers and an order of fries.”</p>

        {audioUrl ? (
          <div className="recording-review">
            <audio src={audioUrl} controls preload="metadata" aria-label="Your recording" />
            <div className="recording-actions">
              <button type="button" className="voice-button" onClick={handleTranscribe} disabled={disabled || isProcessing}>
                {isProcessing ? <span className="spinner" aria-hidden="true" /> : <Icon name="plus" size={18} />}
                {isProcessing ? 'Processing…' : 'Add to order'}
              </button>
              <button type="button" className="discard-button" onClick={handleDiscard} disabled={isProcessing}>Discard</button>
            </div>
          </div>
        ) : (
          <div className="recording-actions">
            <button type="button" className={`voice-button${isRecording ? ' is-recording' : ''}`} onClick={isRecording ? stopRecording : handleStart} disabled={isStarting}>
              <Icon name={isRecording ? 'stop' : 'mic'} size={18} />
              {isRecording ? 'Stop recording' : isStarting ? 'Opening microphone…' : 'Start recording'}
            </button>
            {isRecording && <span className="recording-time">Recording {formatTime(elapsed)}</span>}
          </div>
        )}
        {visibleFeedback && (
          <div className={`voice-feedback${visibleFeedback.error ? ' feedback-error' : ''}`} role={visibleFeedback.error ? 'alert' : 'status'}>
            {!visibleFeedback.error && <Icon name="check" size={17} />}
            <div>
              <strong>{visibleFeedback.message}</strong>
              {visibleFeedback.transcript && <p>“{visibleFeedback.transcript}”</p>}
              {!visibleFeedback.error && <a href="#current-order">Review order <Icon name="arrow" size={15} /></a>}
            </div>
          </div>
        )}
      </div>
    </details>
  );
}
