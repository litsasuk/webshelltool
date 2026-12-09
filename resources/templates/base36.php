<?php
function base36Decode($data) {
    $size = strlen($data);
    if ($size < 4) {
        return '';
    }
    $length = intval(base_convert(substr($data, 0, 4), 36, 10));
    $result = '';
    for ($offset = 4; $offset < $size; $offset += 8) {
        $value = intval(base_convert(substr($data, $offset, 8), 36, 10));
        $result .= chr(($value >> 32) & 255)
            . chr(($value >> 24) & 255)
            . chr(($value >> 16) & 255)
            . chr(($value >> 8) & 255)
            . chr($value & 255);
    }
    return substr($result, 0, $length);
}
