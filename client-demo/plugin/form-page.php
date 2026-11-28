<?php if (!defined('ABSPATH')) { exit; } ?>
<!doctype html>
<html <?php language_attributes(); ?>>
<head>
<meta charset="<?php bloginfo('charset'); ?>"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Demo client · Job application</title>
<?php wp_head(); ?>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f7fa;color:#233047;font:16px/1.6 system-ui,sans-serif}header{background:#fff;border-bottom:1px solid #dde3eb;padding:18px 24px}header>div{max-width:740px;margin:auto;display:flex;justify-content:space-between;gap:16px}header a{color:#485e7b;font-size:14px}main{max-width:740px;margin:36px auto;padding:0 20px 40px}h1{font-size:32px;line-height:1.2;letter-spacing:-.6px;margin:0 0 12px}.intro{color:#57677b;margin:0 0 24px}.notice{font-size:14px;padding:14px 18px;background:#e9eff9;border-radius:6px;color:#314f79;margin-bottom:24px}.form-surface{background:white;border:1px solid #dce3ec;border-radius:10px;padding:26px}label{font-size:14px;font-weight:600}input:not([type=checkbox]):not([type=submit]),select,textarea{display:block;width:100%;padding:10px 12px;border:1px solid #b7c2d1;border-radius:5px;font:16px system-ui,sans-serif;color:#233047;background:white;margin-top:6px}textarea{min-height:110px;resize:vertical}input[type=file]{font-size:14px!important}input[type=checkbox]{width:18px;height:18px;accent-color:#314f79;vertical-align:middle;margin-right:8px}input[type=submit]{border:0;background:#294c7b;color:white;border-radius:5px;padding:12px 22px;font-size:16px;cursor:pointer}input[type=submit]:hover{background:#19375e}input:focus-visible,select:focus-visible,textarea:focus-visible,a:focus-visible{outline:3px solid #658cc2;outline-offset:3px}.wpcf7-list-item{margin:0}.wpcf7-not-valid-tip{font-size:14px}.wpcf7-response-output{margin:20px 0 0!important;font-size:14px}.wpcf7-form p{margin:0 0 20px}.wpcf7-form p:last-of-type{margin-bottom:0}.helper{font-size:13px;color:#57677b;margin:18px 0 0}footer{font-size:13px;color:#57677b;margin-top:24px}@media(max-width:500px){main{margin-top:24px}.form-surface{padding:20px}h1{font-size:28px}header>div{flex-direction:column;gap:2px}}
</style>
</head>
<body <?php body_class(); ?>>
<?php wp_body_open(); ?>
<header><div><strong>Demo client / Careers</strong><a href="<?php echo esc_url(admin_url('admin.php?page=client-demo-inbox')); ?>">Saved applications</a></div></header>
<main>
<h1>Apply for a role</h1>
<p class="intro">A local client website for testing recruitment form integrations.</p>
<div class="notice">Local demo: submissions and CVs are saved in WordPress and sent to the local recruitment backend, which drafts the AI reply for HR. Use test details.</div>
<div class="form-surface"><?php echo do_shortcode('[contact-form-7 id="' . (int) get_option('northstar_demo_form_id') . '"]'); ?></div>
<p class="helper">CV formats: PDF, DOC, DOCX. Maximum size: 5 MB. You can submit the same email and role more than once to test duplicate handling.</p>
<footer>WordPress + Contact Form 7 · Client-side fixture</footer>
</main>
<?php wp_footer(); ?>
</body></html>
