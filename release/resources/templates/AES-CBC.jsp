private String md5Hex(String value) {
    try {
        MessageDigest digest = MessageDigest.getInstance("MD5");
        byte[] result = digest.digest(value.getBytes("ISO-8859-1"));
        StringBuilder text = new StringBuilder();
        for (byte item : result) {
            text.append(String.format("%02x", item & 0xff));
        }
        return text.toString();
    } catch (Exception error) {
        return "";
    }
}

private String aesCbcDecrypt(String data, String password) {
    try {
        String key = password.length() == 16
            ? password
            : md5Hex(password).substring(0, 16);
        Cipher cipher = Cipher.getInstance("AES/CBC/PKCS5Padding");
        SecretKeySpec keySpec = new SecretKeySpec(
            key.getBytes("ISO-8859-1"), "AES"
        );
        IvParameterSpec ivSpec = new IvParameterSpec(new byte[16]);
        cipher.init(Cipher.DECRYPT_MODE, keySpec, ivSpec);
        return new String(
            cipher.doFinal(data.getBytes("ISO-8859-1")),
            "ISO-8859-1"
        );
    } catch (Exception error) {
        return "";
    }
}
