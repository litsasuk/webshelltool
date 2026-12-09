private String base64UrlDecode(String data) {
    try {
        int pad = (4 - data.length() % 4) % 4;
        if (pad > 0) {
            data += "====".substring(0, pad);
        }
        return new String(
            Base64.getUrlDecoder().decode(data), "ISO-8859-1"
        );
    } catch (Exception error) {
        return "";
    }
}
