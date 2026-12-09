private String replaceAlphabet(String text, String from, String to) {
    StringBuilder result = new StringBuilder();
    for (int index = 0; index < text.length(); index++) {
        char ch = text.charAt(index);
        int position = from.indexOf(ch);
        result.append(position >= 0 ? to.charAt(position) : ch);
    }
    return result.toString();
}

private String base64Decode(String data, String alphabet) {
    String standard = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    if (alphabet == null || alphabet.length() != 64) {
        alphabet = standard;
    }
    try {
        String encoded = replaceAlphabet(data, alphabet, standard);
        return new String(
            Base64.getDecoder().decode(encoded), "ISO-8859-1"
        );
    } catch (Exception error) {
        return "";
    }
}
