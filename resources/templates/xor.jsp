private String xorTransform(String data, String key) {
    try {
        byte[] bytes = data.getBytes("ISO-8859-1");
        byte[] keyBytes = key.getBytes("ISO-8859-1");
        if (keyBytes.length == 0) {
            return data;
        }
        for (int index = 0; index < bytes.length; index++) {
            bytes[index] ^= keyBytes[index % keyBytes.length];
        }
        return new String(bytes, "ISO-8859-1");
    } catch (Exception error) {
        return "";
    }
}
