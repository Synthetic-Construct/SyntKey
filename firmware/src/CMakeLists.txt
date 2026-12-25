idf_component_register(SRCS "main.cpp" "ble_link.cpp"
    INCLUDE_DIRS "../include"
    REQUIRES bt nvs_flash esp_timer)
