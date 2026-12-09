<?php
function aesCbcDecrypt($data, $password) {
    $key = strlen($password) === 16
        ? $password
        : substr(md5($password), 0, 16);
    $iv = str_repeat("\0", 16);
    $result = openssl_decrypt(
        $data, 'AES128', $key, OPENSSL_RAW_DATA, $iv
    );
    return $result === false ? '' : $result;
}
