private String hexDecode(String data) {
    String digits = "0123456789abcdef";
    try {
        if ((data.length() & 1) != 0) {
            return "";
        }
        StringBuilder result = new StringBuilder(data.length() / 2);
        for (int i = 0; i < data.length(); i += 2) {
            int high = digits.indexOf(
                Character.toLowerCase(data.charAt(i))
            );
            int low = digits.indexOf(
                Character.toLowerCase(data.charAt(i + 1))
            );
            if (high < 0 || low < 0) {
                return "";
            }
            result.append((char) ((high << 4) | low));
        }
        return result.toString();
    } catch (Exception error) {
        return "";
    }
}
