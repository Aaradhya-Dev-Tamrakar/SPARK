#include "layer1/gate.h"

#include <cmath>

namespace spark::layer1 {

float ComputeMagnitudeG(const AccelSample& sample) {
    return std::sqrt(sample.accel_x_g * sample.accel_x_g +
                      sample.accel_y_g * sample.accel_y_g +
                      sample.accel_z_g * sample.accel_z_g);
}

void ThresholdGate::Reset() {
    below_threshold_ = false;
    below_threshold_since_ms_ = 0;
    last_peak_ms_ = 0;
    queued_ = false;
    has_seen_sample_ = false;
}

GateDecision ThresholdGate::Evaluate(const AccelSample& sample) {
    const float magnitude = ComputeMagnitudeG(sample);
    const bool exceeds = magnitude >= kMagnitudeThresholdG;

    if (!has_seen_sample_) {
        has_seen_sample_ = true;
    }

    // §2.5 step 4: 10s with no new peak clears the queue. Checked before
    // the current sample's own threshold logic so a stale queued_ state
    // never survives a timeout even if this sample itself is below
    // threshold.
    if (queued_ && (sample.timestamp_ms - last_peak_ms_) > kQueueTimeoutMs) {
        queued_ = false;
    }

    // §2.5 step 3: if threshold exceeded -> queue window -> CNN inference.
    // Fall impacts are brief spikes (typically <= 100 ms), so exceedance
    // triggers immediately without requiring a >300 ms sustained hold.
    if (exceeds) {
        below_threshold_ = false;
        below_threshold_since_ms_ = sample.timestamp_ms;
        last_peak_ms_ = sample.timestamp_ms;
        queued_ = true;
        return GateDecision::kTriggerCnn;
    }

    // §2.5 step 2: magnitude < 2.5g -> skip CNN on this sample; track how
    // long magnitude has remained below threshold.
    if (!below_threshold_) {
        below_threshold_ = true;
        below_threshold_since_ms_ = sample.timestamp_ms;
    }
    return GateDecision::kSkip;
}

}  // namespace spark::layer1
