$(function () {
  $('.menu-toggle').on('click', function () { $('.main-nav').toggleClass('open'); });
  $('.slider-next').on('click', function () {
    var $s = $('.slide'), i = $s.index($('.slide.on'));
    $s.removeClass('on').eq((i + 1) % $s.length).addClass('on');
  });
});
