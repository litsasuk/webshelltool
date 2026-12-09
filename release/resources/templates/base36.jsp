private String base36Decode(String data) {
    try {
        if (data.length() < 4) {
            return "";
        }
        int length = Integer.parseInt(data.substring(0, 4), 36);
        StringBuilder result = new StringBuilder();
        for (int i = 4; i + 8 <= data.length(); i += 8) {
            long value = Long.parseLong(data.substring(i, i + 8), 36);
            for (int shift = 32; shift >= 0; shift -= 8) {
                result.append((char) ((value >> shift) & 0xff));
            }
        }
        return result.substring(0, Math.min(length, result.length()));
    } catch (Exception error) {
        return "";
    }
}
