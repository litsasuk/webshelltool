<?php
function aesGcmDecrypt($data, $password) {
    $key = hash('sha256', $password, true);
    if (strlen($data) < 28) {
        return '';
    }
    $iv = substr($data, 0, 12);
    $tag = substr($data, -16);
    $ciphertext = substr($data, 12, -16);
    $result = openssl_decrypt(
        $ciphertext, 'aes-256-gcm', $key, OPENSSL_RAW_DATA, $iv, $tag
    );
    return $result === false ? '' : $result;
}
