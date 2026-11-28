<?php
/**
 * Plugin Name: Northstar Application Bridge
 * Description: Forward a Contact Form 7 application to the recruitment API.
 * Version: 1.0.0
 * Requires PHP: 7.4
 */
if (!defined('ABSPATH')) { exit; }

/** Reusable server-side adapter for other form plugins. Never expose the API key in JavaScript. */
function northstar_forward_application($payload) {
    if (!defined('NORTHSTAR_API_URL') || !defined('NORTHSTAR_API_KEY') || strlen(NORTHSTAR_API_KEY) < 32) {
        return new WP_Error('not_configured', 'Application intake is not configured.');
    }
    $url = rtrim(NORTHSTAR_API_URL, '/') . '/api/applications';
    $scheme = wp_parse_url($url, PHP_URL_SCHEME);
    if ($scheme !== 'https' && !(defined('NORTHSTAR_ALLOW_HTTP') && NORTHSTAR_ALLOW_HTTP && $scheme === 'http')) {
        return new WP_Error('https_required', 'The application API requires HTTPS.');
    }
    $response = wp_remote_post($url, array(
        'headers' => array('Authorization' => 'Bearer ' . NORTHSTAR_API_KEY, 'Content-Type' => 'application/json'),
        'body' => wp_json_encode($payload),
        'timeout' => 20,
        'redirection' => 0,
        'sslverify' => true,
        'limit_response_size' => 16384,
    ));
    if (is_wp_error($response)) { return $response; }
    $code = wp_remote_retrieve_response_code($response);
    $body = json_decode(wp_remote_retrieve_body($response), true);
    if (!in_array($code, array(200, 201), true) || !is_array($body) || !isset($body['status']) || !in_array($body['status'], array('created', 'duplicate'), true)) {
        return new WP_Error('intake_failed', 'We could not save your application. Please try again.');
    }
    return $body;
}

final class Northstar_CF7_Bridge {
    private static ?array $result = null;

    private static function enabled($form) {
        return defined('NORTHSTAR_CF7_FORM_ID') && (int) $form->id() === (int) NORTHSTAR_CF7_FORM_ID;
    }

    public static function forward($form, &$abort, $submission) {
        if (!self::enabled($form) || $abort) { return; }
        self::$result = null;
        $default_fields = array(
            'first_name' => 'first-name', 'last_name' => 'last-name', 'email' => 'your-email',
            'role_id' => 'role-id', 'phone' => 'your-phone', 'portfolio' => 'portfolio',
            'message' => 'your-message', 'consent' => 'application-consent', 'resume' => 'your-cv',
        );
        $fields = function_exists('apply_filters')
            ? call_user_func('apply_filters', 'northstar_application_fields', $default_fields, $form)
            : $default_fields;
        $payload = array();
        foreach (array('first_name', 'last_name', 'email', 'role_id', 'phone', 'portfolio', 'message') as $key) {
            $value = $submission->get_posted_data($fields[$key]);
            // CF7 returns a single-select field (the role) as a one-item array.
            if (is_array($value) && count($value) === 1) { $value = reset($value); }
            // Multi-value fields are rejected rather than silently joined.
            $payload[$key] = is_scalar($value) ? trim((string) $value) : '';
        }
        if ($payload['portfolio'] === '') { $payload['portfolio'] = null; }
        $consent = $submission->get_posted_data($fields['consent']);
        $payload['consent'] = in_array('1', array_map('strval', (array) $consent), true);
        $payload['source'] = 'wordpress:cf7:' . $form->id();
        $files = $submission->uploaded_files();
        $paths = isset($files[$fields['resume']]) ? (array) $files[$fields['resume']] : array();
        $path = count($paths) === 1 ? reset($paths) : false;
        if (!$path || !is_readable($path) || filesize($path) < 1 || filesize($path) > 5 * 1024 * 1024) {
            $abort = true;
            $submission->set_response('Please attach one CV smaller than 5 MB.');
            return;
        }
        $content = file_get_contents($path);
        if ($content === false) {
            $abort = true;
            $submission->set_response('Your CV could not be read. Please upload it again.');
            return;
        }
        $payload['resume_name'] = sanitize_file_name(basename($path));
        $payload['resume_base64'] = base64_encode($content);
        $result = northstar_forward_application($payload);
        if (is_wp_error($result)) {
            $abort = true;
            $submission->set_response('We could not save your application. Please try again. If you already submitted, retrying will not create another application.');
            return;
        }
        self::$result = $result;
    }

    public static function skip_mail($skip, $form) {
        // The API owns acknowledgments. Other forms retain their normal mail behavior.
        return self::enabled($form) && self::$result !== null ? true : $skip;
    }

    public static function result_message($result, $submission) {
        $form = $submission->get_contact_form();
        if (self::enabled($form) && self::$result !== null) {
            $result['message'] = self::$result['status'] === 'duplicate'
                ? 'We already have your application for this role. You do not need to submit it again.'
                : 'Thank you. Your application has been received.';
        }
        return $result;
    }
}
add_action('wpcf7_before_send_mail', array('Northstar_CF7_Bridge', 'forward'), 10, 3);
add_filter('wpcf7_skip_mail', array('Northstar_CF7_Bridge', 'skip_mail'), 10, 2);
add_filter('wpcf7_submission_result', array('Northstar_CF7_Bridge', 'result_message'), 10, 2);
