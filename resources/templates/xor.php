<?php
function xorTransform($data, $key) {
    if ($data === '' || $key === '') {
        return $data;
    }
    $result = '';
    $length = strlen($data);
    $keyLength = strlen($key);
    for ($index = 0; $index < $length; $index++) {
        $result .= $data[$index] ^ $key[$index % $keyLength];
    }
    return $result;
}
