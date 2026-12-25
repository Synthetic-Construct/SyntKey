#pragma once
#include "protocol.h"

namespace ble_link {
struct Request {
    uint32_t session;
    size_t size;
    uint8_t data[syntkey::MAX_FRAME];
};
void start();
bool connected();
uint32_t session();
bool receive(Request& request);
void respond(uint32_t session, const uint8_t (&data)[syntkey::RESPONSE_SIZE]);
}
