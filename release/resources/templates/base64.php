<?php
function base64Decode($data, $alphabet) {
    $standard = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/';
    if (strlen($alphabet) !== 64) {
        $alphabet = $standard;
    }
    $decoded = base64_decode(strtr($data, $alphabet, $standard), true);
    return $decoded === false ? '' : $decoded;
}
