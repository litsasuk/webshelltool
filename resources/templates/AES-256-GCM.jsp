private String aesGcmDecrypt(String data, String password) {
    try {
        byte[] key = MessageDigest.getInstance("SHA-256")
                .digest(password.getBytes("UTF-8"));
        byte[] raw = data.getBytes("ISO-8859-1");
        if (raw.length < 28) {
            return "";
        }
        byte[] iv = new byte[12];
        System.arraycopy(raw, 0, iv, 0, 12);
        byte[] body = new byte[raw.length - 12];
        System.arraycopy(raw, 12, body, 0, body.length);
        Cipher cipher = Cipher.getInstance("AES/GCM/NoPadding");
        cipher.init(
            Cipher.DECRYPT_MODE,
            new SecretKeySpec(key, "AES"),
            new GCMParameterSpec(128, iv)
        );
        return new String(cipher.doFinal(body), "ISO-8859-1");
    } catch (Exception error) {
        return "";
    }
}
