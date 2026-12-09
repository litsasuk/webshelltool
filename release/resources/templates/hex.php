<?php
function hexDecode($data) {
    if (strlen($data) % 2 !== 0 || !ctype_xdigit($data)) {
        return '';
    }
    return hex2bin($data);
}
