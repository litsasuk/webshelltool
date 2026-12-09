<?php
function base64UrlDecode($data) {
    $data = strtr($data, '-_', '+/');
    $data .= str_repeat('=', (4 - strlen($data) % 4) % 4);
    $decoded = base64_decode($data, true);
    return $decoded === false ? '' : $decoded;
}
