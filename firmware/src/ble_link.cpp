#include "ble_link.h"
#include <atomic>
#include <cstring>
#include "esp_log.h"
#include "nvs.h"
#include "freertos/FreeRTOS.h"
#include "freertos/queue.h"
#include "nimble/nimble_port.h"
#include "nimble/nimble_port_freertos.h"
#include "host/ble_hs.h"
#include "host/util/util.h"
#include "host/ble_sm.h"
#include "store/config/ble_store_config.h"
#include "services/gap/ble_svc_gap.h"
#include "services/gatt/ble_svc_gatt.h"

extern "C" void ble_store_config_init(void);

namespace {
// UUID bytes are little-endian in NimBLE.
#define SYNTKEY_UUID(number) BLE_UUID128_INIT(0x54, 0x4e, 0x59, 0x53, 0x4a, 0x51, 0xd4, 0xa1, 0x9d, 0x4b, 0xa8, 0x6b, number, 0x00, 0x8e, 0x75)
const ble_uuid128_t serviceUuid = SYNTKEY_UUID(1);
const ble_uuid128_t commandUuid = SYNTKEY_UUID(2);
const ble_uuid128_t responseUuid = SYNTKEY_UUID(3);
std::atomic<uint32_t> generation{0};
std::atomic<bool> available{false};
uint16_t connection = BLE_HS_CONN_HANDLE_NONE; // NimBLE task only.
uint16_t responseHandle;
uint8_t addressType;
uint32_t pairingPasskey;
bool subscribed = false;
bool authenticated = false;
QueueHandle_t incoming;
QueueHandle_t outgoing;
ble_npl_event responseEvent;
struct Reply { uint32_t session; uint8_t data[syntkey::RESPONSE_SIZE]; };

int access(uint16_t, uint16_t, ble_gatt_access_ctxt* ctxt, void*) {
    if (ctxt->op != BLE_GATT_ACCESS_OP_WRITE_CHR) return BLE_ATT_ERR_READ_NOT_PERMITTED;
    if (!available.load()) return BLE_ATT_ERR_UNLIKELY;
    ble_link::Request request{};
    request.session = generation.load();
    request.size = OS_MBUF_PKTLEN(ctxt->om);
    if (request.size < syntkey::HEADER || request.size > syntkey::MAX_FRAME)
        return BLE_ATT_ERR_INVALID_ATTR_VALUE_LEN;
    if (os_mbuf_copydata(ctxt->om, 0, request.size, request.data) != 0)
        return BLE_ATT_ERR_UNLIKELY;
    return xQueueSend(incoming, &request, 0) == pdTRUE ? 0 : BLE_ATT_ERR_INSUFFICIENT_RES;
}
ble_gatt_chr_def characteristics[3]{};
ble_gatt_svc_def services[2]{};

void sendResponses(ble_npl_event*) {
    Reply reply;
    while (xQueueReceive(outgoing, &reply, 0) == pdTRUE) {
        if (!available.load() || reply.session != generation.load()) continue;
        os_mbuf* buffer = ble_hs_mbuf_from_flat(reply.data, sizeof(reply.data));
        if (buffer) {
            int rc = ble_gatts_notify_custom(connection, responseHandle, buffer);
            if (rc) ESP_LOGW("ble", "Response not sent: %d", rc);
        }
    }
}
void advertise();
int gapEvent(ble_gap_event* event, void*) {
    switch (event->type) {
        case BLE_GAP_EVENT_CONNECT:
            if (event->connect.status == 0) {
                connection = event->connect.conn_handle;
                generation.fetch_add(1);
                available.store(false);
                subscribed = false;
                authenticated = false;
            } else advertise();
            break;
        case BLE_GAP_EVENT_DISCONNECT:
            available.store(false);
            generation.fetch_add(1);
            connection = BLE_HS_CONN_HANDLE_NONE;
            subscribed = false;
            authenticated = false;
            advertise();
            break;
        case BLE_GAP_EVENT_SUBSCRIBE:
            if (event->subscribe.attr_handle == responseHandle) {
                subscribed = event->subscribe.cur_notify != 0;
                available.store(subscribed && authenticated);
                // Re-establish encryption when a bonded Master reconnects.
                if (subscribed && !authenticated) ble_gap_security_initiate(connection);
                if (!event->subscribe.cur_notify) generation.fetch_add(1);
            }
            break;
        case BLE_GAP_EVENT_ENC_CHANGE: {
            ble_gap_conn_desc peer{};
            bool secure = event->enc_change.status == 0 &&
                ble_gap_conn_find(event->enc_change.conn_handle, &peer) == 0 &&
                peer.sec_state.encrypted && peer.sec_state.authenticated && peer.sec_state.key_size == 16;
            authenticated = secure;
            available.store(subscribed && secure);
            if (!secure) {
                generation.fetch_add(1);
                ble_gap_terminate(event->enc_change.conn_handle, BLE_ERR_REM_USER_CONN_TERM);
            }
            break;
        }
        case BLE_GAP_EVENT_PASSKEY_ACTION: {
            if (event->passkey.params.action != BLE_SM_IOACT_DISP) {
                ble_gap_terminate(event->passkey.conn_handle, BLE_ERR_REM_USER_CONN_TERM);
                break;
            }
            ble_sm_io input{};
            input.action = BLE_SM_IOACT_DISP;
            input.passkey = pairingPasskey;
            ble_sm_inject_io(event->passkey.conn_handle, &input);
            break;
        }
        case BLE_GAP_EVENT_REPEAT_PAIRING:
            // Bond replacement requires physical reprovisioning, not a radio request.
            return BLE_GAP_REPEAT_PAIRING_IGNORE;
        case BLE_GAP_EVENT_ADV_COMPLETE: advertise(); break;
        default: break;
    }
    return 0;
}
void advertise() {
    ble_hs_adv_fields fields{};
    fields.flags = BLE_HS_ADV_F_DISC_GEN | BLE_HS_ADV_F_BREDR_UNSUP;
    fields.uuids128 = &serviceUuid;
    fields.num_uuids128 = 1;
    fields.uuids128_is_complete = 1;
    int rc = ble_gap_adv_set_fields(&fields);
    if (rc) { ESP_LOGE("ble", "Advertising fields: %d", rc); return; }
    ble_hs_adv_fields scan{};
    scan.name = reinterpret_cast<const uint8_t*>("SyntKey");
    scan.name_len = 7;
    scan.name_is_complete = 1;
    rc = ble_gap_adv_rsp_set_fields(&scan);
    if (rc) { ESP_LOGE("ble", "Scan response: %d", rc); return; }
    ble_gap_adv_params params{};
    params.conn_mode = BLE_GAP_CONN_MODE_UND;
    params.disc_mode = BLE_GAP_DISC_MODE_GEN;
    rc = ble_gap_adv_start(addressType, nullptr, BLE_HS_FOREVER, &params, gapEvent, nullptr);
    if (rc) ESP_LOGE("ble", "Advertising start: %d", rc);
}
void onHostSync() {
    int rc = ble_hs_util_ensure_addr(0);
    if (!rc) rc = ble_hs_id_infer_auto(0, &addressType);
    if (rc) { ESP_LOGE("ble", "Address setup: %d", rc); return; }
    advertise();
}
void reset(int reason) {
    available.store(false);
    generation.fetch_add(1);
    connection = BLE_HS_CONN_HANDLE_NONE;
    ESP_LOGW("ble", "Host reset: %d", reason);
}
void hostTask(void*) {
    nimble_port_run();
    nimble_port_freertos_deinit();
}
}

namespace ble_link {
void start() {
    nvs_handle_t config;
    if (nvs_open("syntkey", NVS_READONLY, &config) != ESP_OK) {
        ESP_LOGE("ble", "Board is not provisioned. Use the SyntKey installer.");
        return;
    }
    esp_err_t loaded = nvs_get_u32(config, "passkey", &pairingPasskey);
    nvs_close(config);
    if (loaded != ESP_OK || pairingPasskey < 100000 || pairingPasskey > 999999) {
        ESP_LOGE("ble", "Invalid pairing setup. Use the SyntKey installer.");
        return;
    }
    incoming = xQueueCreate(4, sizeof(Request));
    outgoing = xQueueCreate(4, sizeof(Reply));
    if (!incoming || !outgoing) abort();
    ESP_ERROR_CHECK(nimble_port_init());
    ble_svc_gap_init();
    ble_svc_gatt_init();
    characteristics[0].uuid = &commandUuid.u;
    characteristics[0].access_cb = access;
    characteristics[0].flags = BLE_GATT_CHR_F_WRITE | BLE_GATT_CHR_F_WRITE_ENC | BLE_GATT_CHR_F_WRITE_AUTHEN;
    characteristics[1].uuid = &responseUuid.u;
    characteristics[1].access_cb = access;
    characteristics[1].flags = BLE_GATT_CHR_F_NOTIFY;
    characteristics[1].val_handle = &responseHandle;
    services[0].type = BLE_GATT_SVC_TYPE_PRIMARY;
    services[0].uuid = &serviceUuid.u;
    services[0].characteristics = characteristics;
    int rc = ble_gatts_count_cfg(services);
    if (!rc) rc = ble_gatts_add_svcs(services);
    if (!rc) rc = ble_svc_gap_device_name_set("SyntKey");
    if (rc) { ESP_LOGE("ble", "GATT setup failed: %d", rc); abort(); }
    ble_hs_cfg.sync_cb = onHostSync;
    ble_hs_cfg.reset_cb = reset;
    ble_hs_cfg.store_status_cb = ble_store_util_status_rr;
    ble_hs_cfg.sm_io_cap = BLE_HS_IO_DISPLAY_ONLY;
    ble_hs_cfg.sm_bonding = 1;
    ble_hs_cfg.sm_mitm = 1;
    ble_hs_cfg.sm_sc = 1;
    ble_hs_cfg.sm_our_key_dist = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_hs_cfg.sm_their_key_dist = BLE_SM_PAIR_KEY_DIST_ENC | BLE_SM_PAIR_KEY_DIST_ID;
    ble_store_config_init();
    ble_npl_event_init(&responseEvent, sendResponses, nullptr);
    nimble_port_freertos_init(hostTask);
}
bool connected() { return available.load(); }
uint32_t session() { return generation.load(); }
bool receive(Request& request) { return incoming && xQueueReceive(incoming, &request, 0) == pdTRUE; }
void respond(uint32_t sessionId, const uint8_t (&data)[syntkey::RESPONSE_SIZE]) {
    Reply reply{};
    reply.session = sessionId;
    memcpy(reply.data, data, sizeof(data));
    if (xQueueSend(outgoing, &reply, 0) == pdTRUE)
        ble_npl_eventq_put(nimble_port_get_dflt_eventq(), &responseEvent);
}
}
