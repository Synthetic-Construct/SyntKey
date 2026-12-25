#include <cstring>
#include "esp_log.h"
#include "esp_mac.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"
#include "nvs_flash.h"
#include "tinyusb.h"
#include "class/hid/hid_device.h"
#include "ble_link.h"
#include "protocol.h"

namespace {
constexpr uint32_t ARM_MS = 120000;
uint32_t activeSession = 0;
uint32_t armedAt = 0;
bool armed = false;
bool releasePending = true;
SemaphoreHandle_t reportDone;
syntkey::Controller controller;
uint32_t milliseconds() { return uint32_t(esp_timer_get_time() / 1000); }

const uint8_t hidDescriptor[] = { TUD_HID_REPORT_DESC_KEYBOARD() };
const uint8_t configurationDescriptor[] = {
    TUD_CONFIG_DESCRIPTOR(1, 1, 0, TUD_CONFIG_DESC_LEN + TUD_HID_DESC_LEN, 0, 250),
    TUD_HID_DESCRIPTOR(0, 4, HID_ITF_PROTOCOL_KEYBOARD, sizeof(hidDescriptor), 0x81, 8, 10)
};
const char language[] = {0x09, 0x04};
char serial[13];
const char* strings[] = {language, "SyntKey prototype", "SyntKey Keyboard", serial, "Keyboard"};

class Keyboard : public syntkey::Output {
    bool send(uint8_t usage, uint8_t modifiers = 0) {
        uint32_t started = milliseconds();
        while (!tud_hid_ready()) {
            if (!tud_mounted() || tud_suspended() || milliseconds() - started > 100) return false;
            vTaskDelay(pdMS_TO_TICKS(1));
        }
        xSemaphoreTake(reportDone, 0);
        uint8_t keys[6] = {usage};
        if (!tud_hid_keyboard_report(0, modifiers, keys)) return false;
        return xSemaphoreTake(reportDone, pdMS_TO_TICKS(150)) == pdTRUE;
    }
    bool tap(uint8_t usage, uint8_t modifiers = 0) {
        if ((flags() & 3) != 3 || !send(usage, modifiers)) {
            releasePending = true;
            return false;
        }
        vTaskDelay(pdMS_TO_TICKS(12));
        bool released = release();
        vTaskDelay(pdMS_TO_TICKS(12));
        return released;
    }
public:
    uint8_t flags() override {
        bool enabled = armed && ble_link::connected() && ble_link::session() == activeSession &&
                       uint32_t(milliseconds() - armedAt) < ARM_MS && !releasePending;
        return (tud_mounted() && !tud_suspended() ? syntkey::USB_READY : 0) |
               (enabled ? syntkey::ARMED : 0);
    }
    bool release() override {
        bool ok = tud_mounted() && !tud_suspended() && send(0);
        releasePending = !ok;
        return ok;
    }
    bool control(bool enabled) override {
        armed = false;
        releasePending = true;
        if (!enabled) {
            if (tud_mounted() && !tud_suspended()) release();
            ESP_LOGI("syntkey", "Control disabled by client");
            return true;
        }
        if (!ble_link::connected() || ble_link::session() != activeSession ||
            !tud_mounted() || tud_suspended() || !release()) return false;
        armedAt = milliseconds();
        armed = true;
        ESP_LOGI("syntkey", "Control enabled by client for 120s");
        return true;
    }
    bool key(uint8_t usage) override { return tap(usage); }
    bool chord(uint8_t modifiers, uint8_t usage) override { return tap(usage, modifiers); }
    bool character(uint8_t c) override {
        static const uint8_t mapping[128][2] = { HID_ASCII_TO_KEYCODE };
        return tap(mapping[c][1], mapping[c][0] ? KEYBOARD_MODIFIER_LEFTSHIFT : 0);
    }
} keyboard;
}

extern "C" const uint8_t* tud_hid_descriptor_report_cb(uint8_t) { return hidDescriptor; }
extern "C" uint16_t tud_hid_get_report_cb(uint8_t, uint8_t, hid_report_type_t, uint8_t*, uint16_t) { return 0; }
extern "C" void tud_hid_set_report_cb(uint8_t, uint8_t, hid_report_type_t, const uint8_t*, uint16_t) {}
extern "C" void tud_hid_report_complete_cb(uint8_t, const uint8_t*, uint16_t) {
    xSemaphoreGive(reportDone);
}

extern "C" void app_main() {
    esp_err_t err = nvs_flash_init();
    if (err == ESP_ERR_NVS_NO_FREE_PAGES || err == ESP_ERR_NVS_NEW_VERSION_FOUND) {
        ESP_ERROR_CHECK(nvs_flash_erase());
        err = nvs_flash_init();
    }
    ESP_ERROR_CHECK(err);
    reportDone = xSemaphoreCreateBinary();
    if (!reportDone) abort();
    uint8_t mac[6];
    ESP_ERROR_CHECK(esp_read_mac(mac, ESP_MAC_WIFI_STA));
    snprintf(serial, sizeof(serial), "%02X%02X%02X%02X%02X%02X", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
    tinyusb_config_t usb{};
    usb.string_descriptor = strings;
    usb.string_descriptor_count = sizeof(strings) / sizeof(strings[0]);
    usb.configuration_descriptor = configurationDescriptor;
    ESP_ERROR_CHECK(tinyusb_driver_install(&usb));
    ble_link::start();
    ESP_LOGI("syntkey", "Connect a v3 client and select Enable control");

    for (;;) {
        if (activeSession != ble_link::session()) {
            activeSession = ble_link::session();
            armed = false;
            releasePending = true;
            controller.reset();
        }
        if (!tud_mounted() || tud_suspended() || !ble_link::connected() ||
            (armed && uint32_t(milliseconds() - armedAt) >= ARM_MS)) {
            if (armed) releasePending = true;
            armed = false;
        }
        if (releasePending && tud_mounted() && !tud_suspended()) keyboard.release();

        ble_link::Request request;
        if (ble_link::receive(request) && ble_link::connected() &&
            request.session == activeSession && request.session == ble_link::session()) {
            uint8_t reply[syntkey::RESPONSE_SIZE];
            controller.process(request.data, request.size, keyboard, reply);
            ble_link::respond(request.session, reply);
        }
        vTaskDelay(pdMS_TO_TICKS(2));
    }
}
