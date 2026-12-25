#pragma once

#include <stddef.h>
#include <stdint.h>

namespace syntkey {
constexpr uint8_t VERSION = 3;
constexpr size_t MAX_FRAME = 20;
constexpr size_t HEADER = 4;
constexpr size_t RESPONSE_SIZE = 7;
constexpr uint8_t USB_READY = 1;
constexpr uint8_t ARMED = 2;
enum Op : uint8_t { STATUS = 1, TEXT = 2, KEY = 3, RELEASE = 4, CONTROL = 5, CHORD = 6 };
enum Result : uint8_t {
    OK = 0, BAD_FRAME = 1, BAD_VERSION = 2, BAD_OPERATION = 3,
    BAD_PAYLOAD = 4, NOT_ARMED = 5, USB_UNAVAILABLE = 6,
    OUTPUT_FAILED = 7, STALE_ID = 8
};

// USB HID usage codes; shortcuts are always a complete press/release cycle.
inline bool allowedKey(uint8_t key) {
    return key == 0x28 || key == 0x29 || key == 0x2a || key == 0x2b ||
           (key >= 0x4f && key <= 0x52);
}

inline Result validate(const uint8_t* data, size_t size) {
    if (size < HEADER || size > MAX_FRAME) return BAD_FRAME;
    if (data[0] != VERSION) return BAD_VERSION;
    if ((data[2] | data[3]) == 0) return BAD_FRAME;
    switch (data[1]) {
        case STATUS:
        case RELEASE: return size == HEADER ? OK : BAD_PAYLOAD;
        case TEXT:
            if (size == HEADER) return BAD_PAYLOAD;
            for (size_t i = HEADER; i < size; ++i)
                if (data[i] < 0x20 || data[i] > 0x7e) return BAD_PAYLOAD;
            return OK;
        case KEY:
            return size == HEADER + 1 && allowedKey(data[HEADER]) ? OK : BAD_PAYLOAD;
        case CONTROL:
            return size == HEADER + 1 && data[HEADER] <= 1 ? OK : BAD_PAYLOAD;
        case CHORD:
            return size == HEADER + 2 && !(data[HEADER] & ~0x0f) &&
                data[HEADER + 1] >= 0x04 && data[HEADER + 1] <= 0x65 ? OK : BAD_PAYLOAD;
        default: return BAD_OPERATION;
    }
}

class Output {
public:
    virtual ~Output() = default;
    virtual uint8_t flags() = 0;
    virtual bool character(uint8_t ascii) = 0;
    virtual bool key(uint8_t usage) = 0;
    virtual bool release() = 0;
    virtual bool control(bool enabled) = 0;
    virtual bool chord(uint8_t modifiers, uint8_t usage) = 0;
};

class Controller {
    uint16_t lastId_ = 0;
public:
    void reset() { lastId_ = 0; }
    // Called only from the main loop. IDs strictly increase within a connection;
    // rejected/repeated IDs cannot cause duplicate typing after a lost response.
    void process(const uint8_t* data, size_t size, Output& output,
                 uint8_t (&reply)[RESPONSE_SIZE]) {
        reply[0] = VERSION;
        reply[1] = size >= 2 ? data[1] | 0x80 : 0x80;
        reply[2] = size >= 3 ? data[2] : 0;
        reply[3] = size >= 4 ? data[3] : 0;
        reply[4] = validate(data, size);
        reply[5] = output.flags();
        reply[6] = 0;
        if (reply[4] != OK) return;
        uint16_t id = data[2] | (uint16_t(data[3]) << 8);
        if (id <= lastId_) { reply[4] = STALE_ID; return; }
        lastId_ = id;
        if (data[1] == STATUS) return;
        if (data[1] == CONTROL) {
            if (data[HEADER] && !(reply[5] & USB_READY)) {
                reply[4] = USB_UNAVAILABLE;
                return;
            }
            if (!output.control(data[HEADER] != 0)) reply[4] = OUTPUT_FAILED;
            reply[5] = output.flags();
            return;
        }
        if (!(reply[5] & USB_READY)) { reply[4] = USB_UNAVAILABLE; return; }
        if (data[1] == RELEASE) {
            if (!output.release()) reply[4] = OUTPUT_FAILED;
            return;
        }
        if (!(reply[5] & ARMED)) { reply[4] = NOT_ARMED; return; }
        if (data[1] == CHORD) {
            if (output.chord(data[HEADER], data[HEADER + 1])) reply[6] = 1;
            else { reply[4] = OUTPUT_FAILED; output.release(); }
            reply[5] = output.flags();
            return;
        }
        for (size_t i = HEADER; i < size; ++i) {
            // Recheck before each character; USB/BLE can disappear mid-command.
            uint8_t flags = output.flags();
            if ((flags & (USB_READY | ARMED)) != (USB_READY | ARMED)) {
                reply[4] = (flags & USB_READY) ? NOT_ARMED : USB_UNAVAILABLE;
                output.release();
                break;
            }
            bool sent = data[1] == TEXT ? output.character(data[i]) : output.key(data[i]);
            if (!sent) { reply[4] = OUTPUT_FAILED; output.release(); break; }
            ++reply[6];
        }
        reply[5] = output.flags();
    }
};
} // namespace syntkey
